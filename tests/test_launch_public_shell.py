from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.models import Post, SiteSettings
from app.services.shell import _build_palette
from app.utils import utc_now

REPO_ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

PALETTE_SCRIPT = """const documentListeners = {};
function makeElement() {
    const listeners = {};
    return {
        hidden: false,
        value: '',
        textContent: '',
        innerHTML: '',
        addEventListener(name, callback) {
            (listeners[name] = listeners[name] || []).push(callback);
        },
        focus() { document.activeElement = this; },
        dispatch(name) {
            const event = { type: name, target: this };
            (listeners[name] || []).forEach((callback) => callback(event));
        },
    };
}
const elements = {
    palette: makeElement(),
    input: makeElement(),
    list: makeElement(),
    trigger: makeElement(),
    index: { textContent: JSON.stringify(__INDEX__) },
};
elements.palette.hidden = true;
globalThis.document = {
    activeElement: null,
    querySelector() { return null; },
    getElementById(id) {
        return {
            'shell-palette': elements.palette,
            'shell-palette-input': elements.input,
            'shell-palette-list': elements.list,
            'shell-palette-trigger': elements.trigger,
            'shell-palette-index': elements.index,
        }[id] || null;
    },
    addEventListener(name, callback) {
        (documentListeners[name] = documentListeners[name] || []).push(callback);
    },
    removeEventListener(name, callback) {
        documentListeners[name] = (documentListeners[name] || []).filter((item) => item !== callback);
    },
};
globalThis.window = { location: { href: '' } };
const init = (await import('./app/static/js/public/command-palette.js')).default;
init();
elements.trigger.dispatch('click');
const opened = !elements.palette.hidden;
elements.input.value = __QUERY__;
elements.input.dispatch('input');
function press(key) {
    const event = { key, ctrlKey: false, metaKey: false, preventDefault() {} };
    (documentListeners.keydown || []).slice().forEach((callback) => callback(event));
}
if (__ADVANCE__) press('ArrowDown');
press('Enter');
console.log(JSON.stringify({ opened, html: elements.list.innerHTML, href: window.location.href }));
"""


def test_published_post_titles_are_in_the_palette(app, db):
    published = Post(
        title="Published note",
        slug="published-note",
        body="Published body",
        published=True,
        published_at=utc_now(),
    )
    draft = Post(
        title="Unpublished draft",
        slug="unpublished-draft",
        body="Draft body",
        published=False,
    )
    with app.app_context():
        db.session.add_all([published, draft])
        db.session.commit()
        with app.test_request_context("/"):
            palette = _build_palette(())

    post_item = next(item for item in palette if item.label == "Published note")
    assert post_item.url == "/post/published-note"
    assert post_item.kind == "post"
    assert post_item.url.startswith("/post/")
    assert all(item.label != "Unpublished draft" for item in palette)
    assert all(item.label != "Unpublished draft" for item in palette)


@pytest.mark.parametrize(
    ("index", "query", "advance", "expected_url", "expected_label"),
    [
        (
            [],
            "no match & query",
            False,
            "/search?q=no%20match%20%26%20query",
            "no match &amp; query",
        ),
        (
            [{"label": "Launch Guide", "url": "/launch-guide", "kind": "page"}],
            "Launch",
            True,
            "/search?q=Launch",
            "Search the site for “Launch”",
        ),
    ],
)
@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_palette_search_action_works_with_or_without_matches(
    index, query, advance, expected_url, expected_label
):
    script = (
        PALETTE_SCRIPT.replace("__INDEX__", json.dumps(index))
        .replace("__QUERY__", json.dumps(query))
        .replace("__ADVANCE__", json.dumps(advance))
    )
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["opened"] is True
    assert expected_label in state["html"]
    assert state["href"] == expected_url


def test_palette_placeholder_names_the_indexed_content():
    template = (REPO_ROOT / "app/templates/shell/_command_palette.html").read_text()

    assert 'placeholder="Search posts, projects and pages"' in template
    assert 'aria-label="Search posts, projects and pages"' in template
    assert "Enter</kbd> to open or search" in template


def test_mobile_subscribe_form_has_label_csrf_and_privacy_link(app, client, db):
    settings = db.session.execute(
        db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
    ).scalar_one_or_none()
    if settings is None:
        settings = SiteSettings()
        db.session.add(settings)
    settings.site_layout = "shell"
    db.session.commit()

    response = client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    form_match = re.search(
        r'<form[^>]*class="shell-mobile-subscribe"[^>]*>.*?</form>', html, re.DOTALL
    )
    assert form_match is not None
    form = form_match.group(0)
    assert 'method="POST"' in form
    assert '<label for="shell-mobile-newsletter-email">' in form
    assert 'id="shell-mobile-newsletter-email" name="email"' in form
    assert html.count('id="shell-mobile-newsletter-email"') == 1
    assert re.search(r'name="csrf_token" value="[^"]+"', form)
    assert 'href="/privacy"' in form


def test_project_filter_preference_is_limited_to_project_views():
    source = (REPO_ROOT / "app/static/js/public/shell.js").read_text()

    assert (
        "const onProjectsPage = Boolean(scope) && scope.dataset.shellProjects === 'all';" in source
    )
    assert "if (!onProjectsPage) removePreference(FILTER_PREFERENCE);" in source
    assert "const stored = onProjectsPage ? readPreference(FILTER_PREFERENCE) : null;" in source
    assert "if (onProjectsPage) writePreference(FILTER_PREFERENCE, input.value.trim());" in source
