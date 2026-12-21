"""Safe resolution of redirect targets."""

from urllib.parse import unquote, urlparse

from flask import current_app, request, url_for

MAX_REFERRER_LENGTH = 2048
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(scheme: str, netloc: str) -> tuple[str, str, int] | None:
    """Return the comparable origin of an authority, or None when it is unusable."""
    try:
        parsed = urlparse(f"{scheme}://{netloc}")
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if hostname is None or parsed.username is not None or parsed.password is not None:
        return None
    if port is None:
        port = _DEFAULT_PORTS.get(scheme)
    if port is None:
        return None
    return scheme, hostname.lower(), port


def _configured_site_origin() -> tuple[str, str, int] | None:
    config = current_app.config.get("DEVLOG_CONFIG")
    site = getattr(config, "site", None)
    base_url = getattr(site, "base_url", None)
    if not isinstance(base_url, str):
        return None
    try:
        parsed = urlparse(base_url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in _DEFAULT_PORTS or not parsed.netloc or not hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if port is None:
        port = _DEFAULT_PORTS[parsed.scheme]
    return parsed.scheme, hostname.lower(), port


def safe_redirect_url(path_prefix: str = "") -> str:
    """Return a same-origin redirect target, optionally limited to a path prefix."""
    fallback = url_for("public.index")
    referrer = request.referrer
    if not referrer or len(referrer) > MAX_REFERRER_LENGTH or "\\" in referrer:
        return fallback
    try:
        parsed = urlparse(referrer)
    except ValueError:
        return fallback

    if parsed.scheme:
        if parsed.scheme not in _DEFAULT_PORTS or not parsed.netloc:
            return fallback
        if _origin(parsed.scheme, parsed.netloc) != _configured_site_origin():
            return fallback
    elif parsed.netloc:
        return fallback

    path = unquote(parsed.path)
    if "\\" in path or path.startswith("//"):
        return fallback

    if path_prefix:
        prefix = path_prefix.rstrip("/")
        if prefix:
            if path != prefix and not path.startswith(f"{prefix}/"):
                return fallback
        elif not path.startswith("/"):
            return fallback
    return referrer
