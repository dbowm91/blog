from __future__ import annotations

import importlib
import io
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from PIL import Image, TiffImagePlugin
from werkzeug.datastructures import FileStorage

from app.storage import S3StorageBackend, StorageFileInfo
from app.routes.admin.helpers.media import classify_media, upload_media_file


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


def test_media_classification_requires_extension_and_content_match():
    assert classify_media("photo.png", b"\x89PNG\r\n\x1a\nrest") == "image"
    assert classify_media("clip.mp4", b"\x00\x00\x00\x18ftypisom") == "video"
    assert classify_media("clip.mp4", b"not a video") == "other"
    assert classify_media("script.html", b"<script>") == "other"
    assert classify_media("a-report.html.attachment", b"<script>") == "other"


def test_upload_api_stores_other_file_as_attachment_and_forces_download(
    authenticated_client, monkeypatch
):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    monkeypatch.setattr("app.routes.public.media.get_storage", lambda: storage)

    response = authenticated_client.post(
        "/admin/media/upload",
        data={
            "category": "other",
            "file": (io.BytesIO(b"<script>alert(1)</script>"), "report.html"),
        },
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    item = response.get_json()["item"]
    assert item["category"] == "other"
    assert item["display_name"] == "report.html"
    assert item["url"].startswith("/media/download/")
    assert ".attachment" in next(iter(storage.files))

    download = authenticated_client.get(item["url"])
    assert download.status_code == 200
    assert download.data == b"<script>alert(1)</script>"
    assert download.mimetype == "application/octet-stream"
    assert download.headers["Content-Disposition"].startswith("attachment;")
    assert "report.html" in download.headers["Content-Disposition"]
    assert download.headers["X-Content-Type-Options"] == "nosniff"


def test_download_route_rejects_non_attachment_storage_keys(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    storage.save("private.txt", b"private object")
    monkeypatch.setattr("app.routes.public.media.get_storage", lambda: storage)

    response = authenticated_client.get("/media/download/private.txt")

    assert response.status_code == 404


def test_download_route_allows_signature_validated_video_only_as_attachment(
    authenticated_client, monkeypatch
):
    storage = MemoryStorage()
    storage.save("movie.mp4", bytes((0, 0, 0, 24)) + b"ftypisom" + b"0" * 16)
    monkeypatch.setattr("app.routes.public.media.get_storage", lambda: storage)

    response = authenticated_client.get("/media/download/movie.mp4")

    assert response.status_code == 200
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert response.mimetype == "application/octet-stream"


def test_video_upload_accepts_valid_mp4_signature(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    body = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 16

    response = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "video", "file": (io.BytesIO(body), "clip.mp4")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    item = response.get_json()["item"]
    assert item["category"] == "video"
    assert item["mime_type"] == "video/mp4"
    assert item["url"].endswith(".mp4")
    assert storage.files[item["name"]] == body


def test_upload_enforces_configured_max_size(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    monkeypatch.setattr("app.routes.admin.helpers.media.MAX_UPLOAD_SIZE", 4)

    response = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "other", "file": (io.BytesIO(b"12345"), "large.bin")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert "too large" in response.get_json()["error"].lower()
    assert storage.files == {}


def test_upload_returns_safe_error_when_storage_fails(authenticated_client, monkeypatch):
    class BrokenStorage(MemoryStorage):
        def save(self, filename: str, content: bytes) -> str:
            raise OSError("backend failure")

    storage = BrokenStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)

    response = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "other", "file": (io.BytesIO(b"data"), "notes.txt")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "The file could not be stored."}
    assert "backend failure" not in response.get_data(as_text=True)


def test_upload_requires_csrf_when_global_validation_is_enabled(app, authenticated_client):
    previous_csrf = app.config["CSRF_ENABLED"]
    previous_testing = app.config["TESTING"]
    app.config["CSRF_ENABLED"] = True
    app.config["TESTING"] = False
    try:
        response = authenticated_client.post(
            "/admin/media/upload",
            data={"category": "other", "file": (io.BytesIO(b"data"), "notes.txt")},
            headers={"Accept": "application/json"},
            content_type="multipart/form-data",
        )
    finally:
        app.config["CSRF_ENABLED"] = previous_csrf
        app.config["TESTING"] = previous_testing

    assert response.status_code == 403


def test_video_upload_rejects_mismatched_signature(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)

    response = authenticated_client.post(
        "/admin/media/upload",
        data={"category": "video", "file": (io.BytesIO(b"not video"), "clip.mp4")},
        headers={"Accept": "application/json"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert storage.files == {}


def test_editor_media_items_returns_validated_categories(authenticated_client, monkeypatch):
    storage = MemoryStorage()
    storage.save("picture.png", b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    storage.save("movie.mp4", b"\x00\x00\x00\x18ftypisom")
    storage.save("0123456789abcdef0123456789abcdef-document.attachment", b"document")
    storage.save("legacy.txt", b"old unclassified object")
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    monkeypatch.setattr("app.storage.get_storage", lambda: storage)
    media_module = importlib.import_module("app.routes.admin.media")
    monkeypatch.setattr(media_module, "_MEDIA_CACHE", {"files": None, "timestamp": 0})

    response = authenticated_client.get("/admin/media/items")

    assert response.status_code == 200
    items = response.get_json()["items"]
    assert {item["category"] for item in items} == {"image", "video", "other"}
    video = next(item for item in items if item["name"] == "movie.mp4")
    assert video["mime_type"] == "video/mp4"
    page = authenticated_client.get("/admin/media")
    assert page.status_code == 200
    page_html = page.get_data(as_text=True)
    assert "Images (1)" in page_html
    assert "Videos (1)" in page_html
    assert "Other (2)" in page_html
    legacy = next(item for item in items if item["name"] == "legacy.txt")
    assert legacy["category"] == "other"
    assert legacy["url"] is None
    assert legacy["download_url"] is None
    attachment = next(item for item in items if item["name"].endswith("-document.attachment"))
    assert attachment["url"].startswith("/media/download/")
    monkeypatch.setattr("app.routes.public.media.get_storage", lambda: storage)
    download = authenticated_client.get(attachment["url"])
    assert download.status_code == 200
    assert download.mimetype == "application/octet-stream"
    assert download.headers["Content-Disposition"].startswith("attachment;")


def test_s3_attachment_upload_sets_download_content_headers():
    storage = S3StorageBackend("bucket", public_url="https://media.example")
    storage._client = MagicMock()

    storage.save("0123456789abcdef0123456789abcdef-report.html.attachment", b"data")

    storage.client.put_object.assert_called_once_with(
        Bucket="bucket",
        Key="0123456789abcdef0123456789abcdef-report.html.attachment",
        Body=b"data",
        ContentType="application/octet-stream",
        ContentDisposition="attachment",
    )


def test_s3_media_catalog_reads_all_pages():
    storage = S3StorageBackend("bucket")
    storage._client = MagicMock()
    storage.client.list_objects_v2.side_effect = [
        {
            "Contents": [
                {
                    "Key": "image.png",
                    "Size": 10,
                    "LastModified": datetime(2026, 10, 28, tzinfo=timezone.utc),
                }
            ],
            "IsTruncated": True,
            "NextContinuationToken": "next-page",
        },
        {
            "Contents": [
                {
                    "Key": "clip.mp4",
                    "Size": 20,
                    "LastModified": datetime(2026, 10, 29, tzinfo=timezone.utc),
                }
            ],
            "IsTruncated": False,
        },
    ]

    files = storage.list_file_info()

    assert [item.name for item in files] == ["clip.mp4", "image.png"]
    assert storage.client.list_objects_v2.call_count == 2
    assert (
        storage.client.list_objects_v2.call_args_list[1].kwargs["ContinuationToken"] == "next-page"
    )


def _encode_image(format_name: str, size=(16, 10), exif=None) -> bytes:
    output = io.BytesIO()
    image = Image.new("RGB", size, (120, 40, 20))
    save_options = {} if exif is None else {"exif": exif}
    image.save(output, format=format_name, **save_options)
    return output.getvalue()


def _upload_test_image(content: bytes, filename: str, storage: MemoryStorage, monkeypatch):
    def save_processed(name: str, processed: bytes):
        storage.save(name, processed)
        return name, None

    monkeypatch.setattr("app.storage.upload_with_processing", save_processed)
    monkeypatch.setattr("app.routes.admin.helpers.media.get_storage", lambda: storage)
    return upload_media_file(FileStorage(stream=io.BytesIO(content), filename=filename), "image")


@pytest.mark.parametrize(
    ("extension", "format_name"),
    [("png", "PNG"), ("jpg", "JPEG"), ("gif", "GIF"), ("webp", "WEBP")],
)
def test_image_upload_decodes_and_reencodes_supported_formats(extension, format_name, monkeypatch):
    storage = MemoryStorage()
    item, error = _upload_test_image(
        _encode_image(format_name), f"photo.{extension}", storage, monkeypatch
    )

    assert error is None
    assert item is not None
    assert item["name"].endswith(".jpeg" if format_name == "JPEG" else f".{extension}")
    stored = Image.open(io.BytesIO(storage.files[item["name"]]))
    assert stored.format == format_name
    assert not stored.getexif()


def test_image_upload_rejects_corrupt_content_with_a_valid_signature(monkeypatch):
    storage = MemoryStorage()
    item, error = _upload_test_image(
        b"\x89PNG\r\n\x1a\nnot a complete PNG", "photo.png", storage, monkeypatch
    )

    assert item is None
    assert error == "Uploaded file is not a valid image."
    assert storage.files == {}


def test_image_upload_rejects_images_above_the_pixel_limit(monkeypatch):
    output = io.BytesIO()
    Image.new("1", (10_000, 5_000), 0).save(output, format="PNG")
    storage = MemoryStorage()
    item, error = _upload_test_image(output.getvalue(), "large.png", storage, monkeypatch)

    assert item is None
    assert error == "Image dimensions exceed the supported limit."
    assert storage.files == {}


def test_image_upload_strips_exif_and_gps_from_the_stored_original(monkeypatch):
    exif = Image.Exif()
    exif[0x010F] = "Test camera"
    exif[0x0112] = 6
    exif._ifds[0x8825] = {
        1: "N",
        2: tuple(TiffImagePlugin.IFDRational(value, 1) for value in (37, 48, 12)),
    }
    source = _encode_image("JPEG", size=(8, 4), exif=exif)
    source_image = Image.open(io.BytesIO(source))
    source_exif = source_image.getexif()
    assert source_exif[0x010F] == "Test camera"
    assert source_exif.get_ifd(0x8825)[1] == "N"

    storage = MemoryStorage()
    item, error = _upload_test_image(source, "photo.jpg", storage, monkeypatch)

    assert error is None
    assert item is not None
    stored = Image.open(io.BytesIO(storage.files[item["name"]]))
    assert stored.size == (4, 8)
    assert not stored.getexif()
    assert 0x8825 not in stored.getexif()


@pytest.mark.parametrize("format_name,extension", [("GIF", "gif"), ("WEBP", "webp")])
def test_animated_image_upload_preserves_frames_and_timing(format_name, extension, monkeypatch):
    output = io.BytesIO()
    frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
    frames[0].save(
        output,
        format=format_name,
        save_all=True,
        append_images=frames[1:],
        duration=[120, 240],
        loop=0,
    )
    storage = MemoryStorage()
    item, error = _upload_test_image(
        output.getvalue(), f"animation.{extension}", storage, monkeypatch
    )

    assert error is None
    assert item is not None
    stored = Image.open(io.BytesIO(storage.files[item["name"]]))
    assert stored.n_frames == 2
    durations = []
    for frame in range(stored.n_frames):
        stored.seek(frame)
        stored.load()
        durations.append(stored.info["duration"])
    assert durations == [120, 240]
