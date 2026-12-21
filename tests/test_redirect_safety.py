"""Redirect target safety."""

from __future__ import annotations

from dataclasses import replace
from urllib.parse import urlparse

import pytest
from flask import url_for

from app.routes.safe_redirect import MAX_REFERRER_LENGTH, safe_redirect_url


HOSTILE_REFERRERS = (
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    r"/\evil.example/x",
    r"/\\evil.example/x",
    r"https:\evil.example/x",
    "//evil.example/x",
    "https://evil.example/x",
    "http://localhost@evil.example/x",
    "http://evil.example@localhost/x",
    "http://example.com\t@evil.example/x",
    "http://example.com%09@evil.example/x",
    "http://evil.example%0d.example/x",
    "https:///evil.example/x",
    "%2f%2fevil.example/x",
    "",
)


@pytest.mark.parametrize("path_prefix", ("", "/admin"), ids=("no-prefix", "admin-prefix"))
@pytest.mark.parametrize("referrer", HOSTILE_REFERRERS)
def test_hostile_referrers_are_rejected(app, path_prefix, referrer):
    """Schemes, off-site authorities, backslashes and empty values fall back."""
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url(path_prefix) == url_for("public.index")


def test_referrer_outside_the_prefix_is_rejected(app):
    """A local referrer outside the requested section is refused."""
    with app.test_request_context("/", headers={"Referer": "/outside"}):
        assert safe_redirect_url("/admin") == url_for("public.index")


def test_relative_referrer_inside_the_prefix_is_accepted_as_is(app):
    """A relative referrer inside the requested section is preserved."""
    with app.test_request_context("/", headers={"Referer": "/admin/posts"}):
        assert safe_redirect_url("/admin") == "/admin/posts"


def test_absolute_same_site_referrer_inside_the_prefix_is_accepted_as_is(app):
    """An absolute referrer on the configured site authority is preserved."""
    base_url = app.config["DEVLOG_CONFIG"].site.base_url
    parsed_base = urlparse(base_url)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
    referrer = f"{origin}/admin/posts"
    with app.test_request_context("/", base_url=f"{origin}/", headers={"Referer": referrer}):
        assert safe_redirect_url("/admin") == referrer


def test_relative_referrer_with_empty_prefix_is_accepted_as_is(app):
    """An in-site relative referrer is preserved when no section is requested."""
    with app.test_request_context("/", headers={"Referer": "/subscribe"}):
        assert safe_redirect_url() == "/subscribe"


@pytest.mark.parametrize("referrer", ("/admin", "/admin/posts"))
def test_admin_prefix_accepts_path_segment_matches(app, referrer):
    """The prefix itself and its descendants are accepted."""
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url("/admin") == referrer


def test_admin_prefix_rejects_similarly_named_path(app):
    """A prefix must end at a path-segment boundary."""
    with app.test_request_context("/", headers={"Referer": "/administrator"}):
        assert safe_redirect_url("/admin") == url_for("public.index")


def test_referrer_over_length_cap_is_rejected(app):
    """Oversized referrers are not copied into a Location header."""
    referrer = "/" + "a" * MAX_REFERRER_LENGTH
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url() == url_for("public.index")


def test_missing_referrer_falls_back_to_the_index(app):
    """Without a referrer the target is the public index."""
    with app.test_request_context("/"):
        assert safe_redirect_url("/admin") == url_for("public.index")


def _set_site_base_url(app, monkeypatch, base_url: str) -> None:
    config = app.config["DEVLOG_CONFIG"]
    monkeypatch.setitem(
        app.config,
        "DEVLOG_CONFIG",
        replace(config, site=replace(config.site, base_url=base_url)),
    )


@pytest.mark.parametrize(
    ("base_url", "referrer"),
    (
        ("https://Example.com/", "https://example.com/admin/posts"),
        ("https://example.com/", "https://EXAMPLE.COM/admin/posts"),
        ("https://example.com/", "https://example.com:443/admin/posts"),
        ("http://example.com/", "http://example.com:80/admin/posts"),
    ),
)
def test_origin_comparison_normalises_case_and_default_port(app, monkeypatch, base_url, referrer):
    """Host case and an explicit default port do not defeat the origin check."""
    _set_site_base_url(app, monkeypatch, base_url)
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url("/admin") == referrer


@pytest.mark.parametrize(
    "referrer",
    (
        "http://example.com/admin/posts",
        "https://example.com:8443/admin/posts",
        "https://example.com./admin/posts",
    ),
)
def test_a_different_origin_on_the_same_host_is_rejected(app, monkeypatch, referrer):
    """A different scheme or port on the same host is a different origin."""
    _set_site_base_url(app, monkeypatch, "https://example.com/")
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url("/admin") == url_for("public.index")


@pytest.mark.parametrize(
    "referrer",
    (
        "/%2f%2fevil.example/x",
        "/%2F%2Fevil.example/x",
        "/%5c%5cevil.example/x",
        "/%2fevil.example/x",
    ),
)
def test_encoded_separators_in_the_path_are_rejected(app, referrer):
    """Percent-encoded separators cannot smuggle an authority past the check."""
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url() == url_for("public.index")


def test_userinfo_in_the_authority_is_rejected(app, monkeypatch):
    """A userinfo prefix cannot borrow the configured authority."""
    _set_site_base_url(app, monkeypatch, "https://example.com/")
    referrer = "https://example.com@evil.example/x"
    with app.test_request_context("/", headers={"Referer": referrer}):
        assert safe_redirect_url("/admin") == url_for("public.index")
