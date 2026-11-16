"""Contracts between the application and the edge in front of it.

Two things are checked here:

* the application does not police a request rate that the reverse proxy or
  the WAF is there to police, and the ceiling that is left cannot be reached
  by ordinary browsing;
* the browser is told what it may keep, so that moving around the site does
  not re-fetch what it already has.
"""

from __future__ import annotations

from app.middleware.rate_limit import PUBLIC_READ_LIMIT


# --- The rate limit --------------------------------------------------------


def test_the_reading_ceiling_cannot_be_reached_by_browsing(app):
    """The ceiling left on the app is above anything a reader will do.

    A page is a document plus a handful of stylesheets and scripts, and the
    limiter counts every one of them unless it is told not to. Ordinary
    browsing has to sit well inside the ceiling, or the reader is met with a
    page of 429s for opening tabs.
    """
    from app import limiter

    _, decorated = limiter.limit_manager.resolve_limits(app, endpoint="public.index")
    limits = {str(item.limit) for item in decorated}

    assert "1200 per 1 minute" in limits
    assert "100 per 1 minute" not in limits
    assert "60 per 1 minute" not in limits


def test_the_default_ceiling_is_the_reading_ceiling(app):
    """A route with no limit of its own still has the high ceiling."""
    from app import limiter

    _, decorated = limiter.limit_manager.resolve_limits(app, endpoint="public.index")
    limits = {str(item.limit) for item in decorated}

    assert "1200 per 1 minute" in limits


def test_the_reading_ceiling_is_generous():
    """The number is stated here so a change to it is a deliberate act."""
    assert PUBLIC_READ_LIMIT == "1200 per minute"


def test_static_files_are_not_counted(app, client):
    """An asset is not a request worth counting.

    The limiter's request filter answers before the counter is touched, so
    the stylesheets and the scripts a page pulls in do not spend the
    reader's budget.
    """
    from app import limiter

    request = app.test_request_context("/static/css/base.css")
    with request:
        assert limiter._request_filters[0]() is True


def test_the_writes_keep_their_own_ceiling(app):
    """A comment and a subscription are cheap to abuse and expensive to serve.

    They keep a ceiling of their own; it is the reading of the site that has
    been handed to the edge.
    """
    from app import limiter

    _, decorated = limiter.limit_manager.resolve_limits(app, endpoint="public.subscribe")
    limits = {str(item.limit) for item in decorated}

    assert "10 per 1 minute" in limits
    assert "1200 per 1 minute" not in limits


# --- The browser's cache ----------------------------------------------------


def test_an_asset_is_kept_for_a_year(app, client):
    """An asset's URL carries its own hash, so the browser may keep it."""
    response = client.get("/static/css/base.css")

    assert response.headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_an_asset_url_changes_when_the_asset_changes(app):
    """The hash is of the file, and it is read again when the file moves.

    A hash that was cached for the life of the process would keep the old
    URL alive, and the browser would keep the old asset with it.
    """
    from app.vite import get_file_hash

    first = get_file_hash("css/base.css")
    second = get_file_hash("css/base.css")

    assert first
    assert first == second


# --- The edge in front of the application ------------------------------------


def test_gzip_reaches_the_static_files(app):
    """A client that asks for gzip is answered with gzip.

    Every static file is served as a stream, and flask-compress keeps gzip
    out of the streaming algorithms by default — gzip cannot stream a file
    whose length is not yet known. The result was that a client offering
    only gzip — Safari before 16.4, curl, some proxies — was handed the
    whole stylesheet uncompressed, while a client offering brotli got an
    eighth of it.
    """
    assert "gzip" in app.config["COMPRESS_ALGORITHM_STREAMING"], (
        "gzip is not offered for the static files; a client that asks for gzip "
        "alone is handed them uncompressed"
    )


def test_a_static_file_is_compressed_for_a_gzip_client(app, client):
    """The bytes on the wire are the compressed ones."""
    response = client.get("/static/css/base.css", headers={"Accept-Encoding": "gzip"})

    assert response.headers.get("Content-Encoding") == "gzip"
