from __future__ import annotations

import importlib
import io
from datetime import datetime, timezone
from pathlib import Path

import pytest
from app.routes.admin.helpers.media import classify_media
from app.storage import StorageFileInfo


AUDIO_SAMPLES = (
    ("mp3", b"ID3\x04\x00\x00", "audio/mpeg"),
    ("m4a", b"\x00\x00\x00\x18ftypM4A ", "audio/mp4"),
    ("ogg", b"OggS\x00", "audio/ogg"),
    ("wav", b"RIFF\x00\x00\x00\x00WAVE", "audio/wav"),
    ("flac", b"fLaC\x00", "audio/flac"),
)


class MemoryStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def save(self, filename: str, content: bytes) -> str:
        self.files[filename] = content
        return filename

    def load(self, filename: str) -> bytes | None:
        return self.files.get(filename)

    def open_stream(self, filename: str):
        content = self.files.get(filename)
        return None if content is None else io.BytesIO(content)

    def delete(self, filename: str) -> bool:
        return self.files.pop(filename, None) is not None

    def exists(self, filename: str) -> bool:
        return filename in self.files

    def url(self, filename: str) -> str:
        return f"/static/uploads/{filename}"

    def list_file_info(self, prefix: str = "") -> list[StorageFileInfo]:
        return [
            StorageFileInfo(
                name=name,
                size=len(content),
                mtime=datetime.now(timezone.utc),
                url=self.url(name),
            )
            for name, content in self.files.items()
            if name.startswith(prefix)
        ]

    def read_header(self, filename: str, length: int = 32) -> bytes:
        return self.files.get(filename, b"")[:length]


@pytest.mark.parametrize(("extension", "header", "mime_type"), AUDIO_SAMPLES)
def test_audio_classification_requires_matching_extension_and_signature(
    extension, header, mime_type
):
    assert classify_media(f"track.{extension}", header) == "audio"
    assert classify_media(f"track.{extension}", b"not audio") == "other"
    assert classify_media("track.mp3", header) == ("audio" if extension == "mp3" else "other")
    assert mime_type.startswith("audio/")


def test_mp3_frame_sync_is_a_supported_audio_signature():
    assert classify_media("track.mp3", b"\xff\xe3\x90\x64") == "audio"
    assert classify_media("track.mp3", b"\xff\x1f\x90\x64") == "other"


@pytest.mark.parametrize(("extension", "header", "mime_type"), AUDIO_SAMPLES)
def test_audio_upload_catalog_and_media_library_use_direct_playback_urls(
    authenticated_client, monkeypatch, extension, header, mime_type
):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    monkeypatch.setattr("app.routes.public.media.get_storage", lambda: storage)
    monkeypatch.setattr("app.storage.get_storage", lambda: storage)
    media_module = importlib.import_module("app.routes.admin.media")
    monkeypatch.setattr(media_module, "_MEDIA_CACHE", {"files": None, "timestamp": 0})
    content = header + b"audio data"

    uploaded = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "audio", "file": (io.BytesIO(content), f"track.{extension}")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert uploaded.status_code == 201
    upload_item = uploaded.get_json()["item"]
    assert upload_item["category"] == "audio"
    assert upload_item["mime_type"] == mime_type
    assert upload_item["name"].endswith(f".{extension}")
    assert upload_item["url"] == storage.url(upload_item["name"])
    assert storage.files[upload_item["name"]] == content

    catalog = authenticated_client.get("/admin/media/items?category=audio")
    assert catalog.status_code == 200
    item = catalog.get_json()["items"][0]
    assert item["category"] == "audio"
    assert item["mime_type"] == mime_type
    assert item["url"] == storage.url(upload_item["name"])
    assert item["download_url"].startswith("/media/download/")
    download = authenticated_client.get(item["download_url"])
    assert download.status_code == 200
    assert download.data == content
    assert download.mimetype == "application/octet-stream"
    assert download.headers["Content-Disposition"].startswith("attachment;")

    page = authenticated_client.get("/admin/media?category=audio")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "Audio (1)" in html
    assert '<audio controls preload="metadata"' in html
    assert "Copy URL" in html
    assert "Download" in html


def test_audio_upload_rejects_spoofed_and_unsupported_formats(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    spoofed = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "audio", "file": (io.BytesIO(b"not audio"), "track.mp3")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )
    unsupported = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "audio", "file": (io.BytesIO(b"audio data"), "track.aac")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert spoofed.status_code == 400
    assert "does not match" in spoofed.get_json()["error"]
    assert unsupported.status_code == 400
    assert "MP3, M4A, OGG, WAV, and FLAC" in unsupported.get_json()["error"]
    assert storage.files == {}


def test_audio_picker_and_retry_contracts_include_audio_and_reset_inputs():
    root = Path(__file__).resolve().parents[1]
    picker = (root / "app/static/js/admin/media-picker.js").read_text()
    upload = (root / "app/static/js/upload.js").read_text()
    editor = (root / "app/templates/admin/_editor_body.html").read_text()

    assert "if (item.category === 'audio')" in picker
    assert all(
        mime_type in picker
        for mime_type in ("audio/mpeg", "audio/mp4", "audio/ogg", "audio/wav", "audio/flac")
    )
    assert '<audio controls preload="metadata">' in picker
    assert "markup.startsWith('<video') || markup.startsWith('<audio')" in picker
    assert 'option value="audio"' in editor
    assert "AUDIO_ACCEPT" in upload
    assert "fileInput.value = '';" in upload
    category_handler = upload.split("uploadCategory.addEventListener('change', () => {", 1)[
        1
    ].split("});", 1)[0]
    failure_handler = upload.split("const failUpload = (session, message) => {", 1)[1].split(
        "};", 1
    )[0]
    new_selection_handler = upload.split("const handleUpload = (file) => {", 1)[1].split("};", 1)[0]
    assert category_handler.index("updateAcceptedTypes();") < category_handler.index(
        "fileInput.value = '';"
    )
    assert "hideUploadError();" in category_handler
    assert "hideUploadError();" in failure_handler
    assert "fileInput.value = '';" in failure_handler
    assert "hideUploadError();" in new_selection_handler
