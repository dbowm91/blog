"""Vite integration for content-hashed static assets."""

import hashlib
import json
from pathlib import Path
from typing import Optional
from flask import Flask

from app.config import CDN_URL


_manifest_cache: Optional[dict] = None
_manifest_path = Path(__file__).parent / "static" / "dist" / ".vite" / "manifest.json"
_css_hash_cache: dict[str, tuple[float, str]] = {}


def _get_base_url() -> str:
    """Get the base URL for static assets, respecting CDN_URL if configured."""
    return CDN_URL if CDN_URL else ""


def get_manifest() -> dict:
    """Load and cache the Vite manifest file."""
    global _manifest_cache
    if _manifest_cache is None:
        if _manifest_path.exists():
            with open(_manifest_path) as f:
                _manifest_cache = json.load(f)
        else:
            _manifest_cache = {}
    return _manifest_cache


def get_file_hash(filepath: str) -> Optional[str]:
    """Calculate a content hash for a file, for cache busting.

    The hash is what makes the asset's URL change when the asset changes, so
    the browser can be told to keep the copy it has for a year and still be
    given the new one the moment the file moves.

    The cache is keyed on the file's modification time rather than on its
    name: a file that has not moved keeps its hash without being read again,
    and a file that has moved is read again. A cache keyed on the name alone
    would keep serving the old hash for the life of the process, and the
    browser would keep serving the old asset with it.
    """
    full_path = Path(__file__).parent / "static" / filepath
    try:
        modified = full_path.stat().st_mtime
    except OSError:
        return None

    cached = _css_hash_cache.get(filepath)
    if cached is not None and cached[0] == modified:
        return cached[1]

    try:
        content = full_path.read_bytes()
    except OSError:
        return None

    file_hash = hashlib.md5(content).hexdigest()[:8]
    _css_hash_cache[filepath] = (modified, file_hash)
    return file_hash


def vite_static_path(url: str) -> str:
    """The URL of a static asset without a content hash.

    Most assets carry a hash in their query string so a changed file reaches
    the browser. A few cannot: a font is named by the stylesheet that
    declares it, and that stylesheet says ``url('../fonts/x.woff2')`` —
    a plain path. A preload for such a file has to name that same plain
    path, or the browser fetches the font twice, once under the preload's
    URL and once under the stylesheet's, and neither copy warms the other.
    """
    base = _get_base_url()

    if url.startswith("/"):
        url = url[1:]
    if url.startswith("static/"):
        url = url[len("static/") :]

    return f"{base}/static/{url}"


def vite_asset(url: str) -> str:
    """Get the content-hashed URL for a static asset.

    When a Vite manifest is available, JS entry points resolve to their
    content-hashed build output. CSS and other source assets receive a
    content-hash query string when the source file exists. Without a build,
    the helper returns the original source path as a development fallback.

    If CDN_URL is configured, prepends it to the asset URL.
    """
    manifest = get_manifest()
    base = _get_base_url()

    # Normalize the URL path (remove /static/ prefix if present)
    if url.startswith("/"):
        url = url[1:]
    if url.startswith("static/"):
        url = url[len("static/") :]

    # Look up in manifest (for JS files processed by Vite)
    if url in manifest:
        hashed_path = manifest[url].get("file", url)
        return f"{base}/static/dist/{hashed_path}"

    # For non-JS files, append content hash as query string
    file_hash = get_file_hash(url)
    if file_hash:
        return f"{base}/static/{url}?v={file_hash}"

    # Fallback: return original URL
    return f"{base}/static/{url}"


def init_vite(app: Flask) -> None:
    """Initialize Vite integration with Flask app."""
    app.jinja_env.globals["vite_asset"] = vite_asset
