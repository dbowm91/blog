"""Image handling helpers for admin routes."""

import io
import uuid
import warnings
from typing import Any

from PIL import Image, ImageOps
from werkzeug.datastructures import FileStorage

from app.config import MAX_UPLOAD_SIZE
from app.routes.admin.helpers.shared import ALLOWED_EXTENSIONS

signatures = {
    b"\x89PNG\r\n\x1a\n": "png",
    b"\xff\xd8\xff": "jpeg",
    b"GIF87a": "gif",
    b"GIF89a": "gif",
    b"RIFF": "webp",
}

MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 16_384
_IMAGE_FORMATS = {"png": "PNG", "jpeg": "JPEG", "gif": "GIF", "webp": "WEBP"}


def _detect_image_type(header: bytes) -> str | None:
    for sig, ext in signatures.items():
        if header.startswith(sig):
            if ext == "webp" and (len(header) < 12 or header[8:12] != b"WEBP"):
                return None
            return ext
    return None


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _validate_dimensions(image) -> int:
    width, height = image.size
    if (
        width <= 0
        or height <= 0
        or width > MAX_IMAGE_DIMENSION
        or height > MAX_IMAGE_DIMENSION
        or width * height > MAX_IMAGE_PIXELS
    ):
        raise ValueError("Image dimensions exceed the supported limit.")
    return width * height


def _sanitize_image(content: bytes, detected: str) -> tuple[bytes | None, str | None]:
    image_format = _IMAGE_FORMATS[detected]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as verification:
                if verification.format != image_format:
                    return None, "Uploaded image format does not match its file extension."
                _validate_dimensions(verification)
                verification.verify()

            with Image.open(io.BytesIO(content)) as image:
                _validate_dimensions(image)
                frame_count = getattr(image, "n_frames", 1)
                frames = []
                durations = []
                disposals = []
                total_pixels = 0
                for index in range(frame_count):
                    image.seek(index)
                    frame = ImageOps.exif_transpose(image.copy())
                    total_pixels += _validate_dimensions(frame)
                    if total_pixels > MAX_IMAGE_PIXELS:
                        return None, "Image dimensions exceed the supported limit."
                    frame.load()
                    frame.info.pop("exif", None)
                    frames.append(frame)
                    durations.append(int(image.info.get("duration", 0) or 0))
                    disposals.append(
                        getattr(image, "disposal_method", image.info.get("disposal", 0)) or 0
                    )

                output = io.BytesIO()
                options: dict[str, Any] = {}
                if image_format == "JPEG":
                    options.update(quality=90, optimize=True)
                elif image_format == "PNG":
                    options["optimize"] = True
                elif image_format == "WEBP":
                    options.update(quality=90, method=6)
                elif image_format == "GIF":
                    options["optimize"] = True
                if frame_count > 1:
                    options.update(
                        save_all=True,
                        append_images=frames[1:],
                        duration=durations,
                        loop=int(image.info.get("loop", 0) or 0),
                    )
                    if image_format == "GIF":
                        options["disposal"] = disposals
                frames[0].save(output, format=image_format, **options)
                return output.getvalue(), None
    except ValueError as exc:
        if str(exc) == "Image dimensions exceed the supported limit.":
            return None, str(exc)
        return None, "Uploaded file is not a valid image."
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None, "Image dimensions exceed the supported limit."
    except (OSError, SyntaxError, TypeError):
        return None, "Uploaded file is not a valid image."


def _save_image(
    file: FileStorage,
) -> tuple[str | None, str | None]:
    if file and file.filename and _allowed_file(file.filename):
        header = file.read(32)
        file.seek(0, 2)
        size = file.tell()
        file.seek(0)
        if size > MAX_UPLOAD_SIZE:
            return (
                None,
                f"File too large. Maximum size is {MAX_UPLOAD_SIZE // (1024 * 1024)}MB.",
            )
        detected = _detect_image_type(header)
        if detected not in ("png", "jpeg", "gif", "webp"):
            return None, "Uploaded file is not a valid image."
        extension = file.filename.rsplit(".", 1)[1].lower()
        expected = "jpeg" if extension in {"jpg", "jpeg"} else extension
        if expected != detected:
            return None, "Uploaded image format does not match its file extension."
        sanitized, error = _sanitize_image(file.read(), detected)
        if error or sanitized is None:
            return None, error or "Uploaded file is not a valid image."
        if len(sanitized) > MAX_UPLOAD_SIZE:
            return (
                None,
                f"File too large. Maximum size is {MAX_UPLOAD_SIZE // (1024 * 1024)}MB.",
            )
        filename = f"{uuid.uuid4().hex}.{detected}"

        from app.storage import upload_with_processing

        result_filename, error = upload_with_processing(filename, sanitized)
        if error:
            return None, error
        return result_filename, None
    return None, None
