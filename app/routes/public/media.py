"""Serve uploaded media and safe public downloads for Markdown attachments."""

from __future__ import annotations

import re

from flask import Blueprint, abort, current_app, send_file, send_from_directory
from flask.typing import ResponseReturnValue
from werkzeug.utils import secure_filename

from app.routes.admin.helpers.media import classify_media
from app.storage import LocalStorageBackend, get_storage

_ATTACHMENT_RE = re.compile(r"^[0-9a-f]{32}-(.+)\.attachment$")


def register_media_routes(blueprint: Blueprint) -> None:
    """Register the public media routes."""

    @blueprint.route("/static/uploads/<path:filename>")
    def uploaded_file(filename: str) -> ResponseReturnValue:
        upload_folder = current_app.config.get("UPLOAD_FOLDER")
        if not upload_folder:
            return ("Not Found", 404)
        return send_from_directory(upload_folder, filename)

    @blueprint.get("/media/download/<path:filename>")
    def download_media(filename: str) -> ResponseReturnValue:
        if "/" in filename or "\\" in filename:
            abort(404)
        if filename in {"", ".", ".."} or secure_filename(filename) != filename:
            abort(404)
        match = _ATTACHMENT_RE.fullmatch(filename)
        storage = get_storage()
        if not storage.exists(filename):
            abort(404)
        if match is None:
            try:
                header = storage.read_header(filename)
            except Exception:
                abort(404)
            if classify_media(filename, header) not in {"image", "video", "audio"}:
                abort(404)
        display_name = secure_filename(match.group(1)) if match else secure_filename(filename)
        if not display_name:
            abort(404)

        if isinstance(storage, LocalStorageBackend):
            try:
                response = send_file(
                    storage.path(filename),
                    mimetype="application/octet-stream",
                    as_attachment=True,
                    download_name=display_name,
                    max_age=0,
                    conditional=True,
                )
            except OSError:
                abort(404)
        else:
            try:
                body = storage.open_stream(filename)
            except Exception:
                abort(404)
            if body is None:
                abort(404)

            def stream_chunks():
                try:
                    while True:
                        chunk = body.read(64 * 1024)
                        if not chunk:
                            break
                        yield chunk
                finally:
                    body.close()

            response = current_app.response_class(stream_chunks())
            response.headers.set("Content-Disposition", "attachment", filename=display_name)

        response.headers["Content-Type"] = "application/octet-stream"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        return response
