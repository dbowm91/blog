from __future__ import annotations

import io

import pytest

import app.routes.public.media as media_route
from app.storage import LocalStorageBackend


PNG_HEADER = b"\x89PNG\r\n\x1a\n"
MP4_HEADER = b"\x00\x00\x00\x00ftyp"
ATTACHMENT = "0123456789abcdef0123456789abcdef-notes.txt.attachment"


@pytest.mark.parametrize(
    ("filename", "payload"),
    [
        ("picture.png", PNG_HEADER + b"pixels"),
        ("movie.mp4", MP4_HEADER + b"video"),
        ("recording.wav", b"RIFF0000WAVEdata"),
        (ATTACHMENT, b"arbitrary attachment bytes"),
    ],
)
def test_allowed_media_is_downloaded_with_safe_headers(
    client, tmp_path, monkeypatch, filename, payload
):
    storage = LocalStorageBackend(str(tmp_path))
    storage.save(filename, payload)
    monkeypatch.setattr(media_route, "get_storage", lambda: storage)

    response = client.get(f"/media/download/{filename}")

    assert response.status_code == 200
    assert response.data == payload
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert "attachment" in response.headers["Content-Disposition"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"


def test_local_download_supports_byte_ranges(client, tmp_path, monkeypatch):
    storage = LocalStorageBackend(str(tmp_path))
    storage.save("movie.mp4", MP4_HEADER + b"abcdef")
    monkeypatch.setattr(media_route, "get_storage", lambda: storage)

    response = client.get("/media/download/movie.mp4", headers={"Range": "bytes=8-10"})

    assert response.status_code == 206
    assert response.data == b"abc"
    assert response.headers["Content-Range"] == "bytes 8-10/14"
    assert response.headers["Accept-Ranges"] == "bytes"


@pytest.mark.parametrize(
    ("filename", "payload"),
    [("readme.txt", b"not media"), ("broken.png", b"not a png")],
)
def test_unsupported_or_mismatched_media_is_not_downloaded(
    client, tmp_path, monkeypatch, filename, payload
):
    storage = LocalStorageBackend(str(tmp_path))
    storage.save(filename, payload)
    monkeypatch.setattr(media_route, "get_storage", lambda: storage)

    response = client.get(f"/media/download/{filename}")

    assert response.status_code == 404


def test_missing_and_unsafe_download_paths_are_not_found(client, tmp_path, monkeypatch):
    storage = LocalStorageBackend(str(tmp_path))
    storage.save("picture.png", PNG_HEADER + b"pixels")
    monkeypatch.setattr(media_route, "get_storage", lambda: storage)

    assert client.get("/media/download/missing.png").status_code == 404
    assert client.get("/media/download/subdir/picture.png").status_code == 404
    assert client.get("/media/download/%5C%5Coutside.png").status_code in {400, 404}


def test_s3_download_streams_without_calling_load(client, monkeypatch):
    payload = MP4_HEADER + b"x" * 100_000
    body = io.BytesIO(payload)

    class S3LikeStorage:
        def exists(self, filename):
            return filename == "movie.mp4"

        def read_header(self, filename, length=32):
            return payload[:length]

        def open_stream(self, filename):
            return body

        def load(self, filename):
            raise AssertionError("download must not load the complete object")

    monkeypatch.setattr(media_route, "get_storage", S3LikeStorage)

    response = client.get("/media/download/movie.mp4")

    assert response.status_code == 200
    assert response.data == payload
    assert body.closed
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert "attachment" in response.headers["Content-Disposition"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"
