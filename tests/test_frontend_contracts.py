"""Frontend contract tests for public interaction and build correctness.

These are fast, deterministic assertions over the rendered markup, the module
sources and (when a build exists) the Vite manifest. Browser-level checks live
in ``tests/e2e/test_frontend_interactions.py``, where they run against the e2e
application's own database.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
JS_DIR = REPO_ROOT / "app" / "static" / "js"
TEMPLATE_DIR = REPO_ROOT / "app" / "templates"
DIST_DIR = REPO_ROOT / "app" / "static" / "dist"
MANIFEST_PATH = DIST_DIR / ".vite" / "manifest.json"

NODE = shutil.which("node")

requires_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
requires_frontend_build = pytest.mark.skipif(
    not MANIFEST_PATH.exists(),
    reason="frontend bundle not built (run `npm run build`)",
)


def read_js(*parts: str) -> str:
    return JS_DIR.joinpath(*parts).read_text(encoding="utf-8")


def read_template(*parts: str) -> str:
    return TEMPLATE_DIR.joinpath(*parts).read_text(encoding="utf-8")


def run_node(script: str) -> str:
    assert NODE is not None
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0, f"node failed:\n{result.stderr}"
    return result.stdout


def button_tags(html: str) -> list[str]:
    return re.findall(r"<button\b[^>]*>", html)


def heading_entries(html: str) -> list[tuple[int, str]]:
    """Return the (level, text) of every heading in document order."""
    entries: list[tuple[int, str]] = []
    for match in re.finditer(r"<h([1-6])\b[^>]*>(.*?)</h\1>", html, re.DOTALL):
        text = re.sub(r"<[^>]+>", " ", match.group(2))
        text = re.sub(r"\s+", " ", text).strip()
        entries.append((int(match.group(1)), text))
    return entries


def region_html(html: str, start_tag: str, end_tag: str) -> str:
    start = html.index(start_tag)
    end = html.index(end_tag, start) + len(end_tag)
    return html[start:end]


def sidebar_region(html: str) -> str:
    return region_html(html, "<aside", "</aside>")


def footer_region(html: str) -> str:
    start = html.rindex("<footer")
    return html[start : html.index("</footer>", start)]


def main_region(html: str) -> str:
    return region_html(html, "<main", "</main>")


def meta_content(html: str, attribute: str) -> str | None:
    """Return the content of the first <meta> carrying the given attribute."""
    match = re.search(r"<meta\b[^>]*" + re.escape(attribute) + r"[^>]*>", html)
    if not match:
        return None
    content = re.search(r'content="([^"]*)"', match.group(0))
    return content.group(1) if content else None


def load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# FE-INT-01 — lightbox visibility contract
# ---------------------------------------------------------------------------


def test_lightbox_markup_carries_the_visibility_contract(client, sample_post):
    html = client.get(f"/post/{sample_post.slug}").data.decode()

    assert 'class="lightbox hidden"' in html
    assert 'id="lightbox"' in html
    assert 'aria-hidden="true"' in html

    for css_class in ("lightbox-close", "lightbox-prev", "lightbox-next"):
        tags = [t for t in button_tags(html) if css_class in t]
        assert tags, f"no button with class {css_class}"
        assert all('type="button"' in tag for tag in tags), f"{css_class} missing type=button"

    img_tag = re.search(r'<img[^>]*class="lightbox-img"[^>]*>', html)
    assert img_tag, "lightbox image element missing"
    src = re.search(r'src="([^"]*)"', img_tag.group(0))
    assert src is not None, "lightbox image has no src attribute"
    assert src.group(1).strip(), "lightbox image src must not be empty"


def test_lightbox_js_uses_hidden_as_visibility_source_of_truth():
    src = read_js("public", "lightbox.js")

    open_block = src.split("const openLightbox")[1].split("const closeLightbox")[0]
    close_block = src.split("const closeLightbox")[1].split("const prevImage")[0]

    assert "classList.remove('hidden')" in open_block
    assert "classList.add('open')" in open_block
    assert "document.body.style.overflow = 'hidden'" in open_block

    assert "classList.add('hidden')" in close_block
    assert "classList.remove('open')" in close_block
    assert "previousBodyOverflow" in close_block
    assert "document.body.style.overflow = previousBodyOverflow" in close_block
    assert "document.body.style.overflow = ''" not in close_block


# ---------------------------------------------------------------------------
# FE-INT-02 — one producer for heading ids
# ---------------------------------------------------------------------------


def test_toc_and_anchor_links_import_the_shared_slug_module():
    toc = read_js("public", "toc.js")
    anchors = read_js("public", "anchor-links.js")

    assert "shared/heading-slug.js" in toc
    assert "shared/heading-slug.js" in anchors
    assert "heading-${index}" not in toc
    assert "heading-${" not in toc


def test_shared_slug_module_is_not_globbed_as_a_page_module():
    main = read_js("main.js")
    assert "heading-slug" not in main


@requires_node
def test_shared_slug_generator_is_deterministic_and_collision_safe():
    script = """
    const m = await import('./app/static/js/shared/heading-slug.js');
    const makeHeading = (text, id = '') => ({
        id,
        tagName: 'H2',
        textContent: text,
        cloneNode: () => ({ querySelectorAll: () => [], textContent: text }),
    });
    const used = new Set();
    const first = m.assignHeadingId(makeHeading('Hello World'), used);
    const second = m.assignHeadingId(makeHeading('Hello World'), used);
    const third = m.assignHeadingId(makeHeading('Hello, World!'), used);
    const blank = m.assignHeadingId(makeHeading('   '), used);
    const repeat = m.slugifyHeading('  A B  c ');
    console.log(JSON.stringify({ first, second, third, blank, repeat }));
    """
    out = json.loads(run_node(script))

    assert out["first"] == "hello-world"
    assert out["second"] == "hello-world-1"
    assert out["third"] == "hello-world-2"
    assert out["blank"] == "h2"
    assert out["repeat"] == "a-b-c"


# ---------------------------------------------------------------------------
# FE-INT-03 — copy link produces a usable URL
# ---------------------------------------------------------------------------


def test_anchor_links_does_not_concatenate_two_urls():
    src = read_js("public", "anchor-links.js")

    assert "window.location.origin + window.location.pathname" not in src
    assert "location.origin" not in src
    assert "const fullUrl = anchor.href;" in src


@requires_node
def test_anchor_href_resolves_to_an_absolute_url():
    script = """
    const base = 'https://example.test/post/a-post';
    const anchor = { href: new URL('#a-heading', base).href };
    console.log(JSON.stringify({ href: anchor.href }));
    """
    out = json.loads(run_node(script))
    assert out["href"].startswith("https://example.test/post/a-post#")
    assert out["href"].count("https://") == 1


def test_the_anchor_is_appended_to_the_heading_itself():
    src = read_js("public", "anchor-links.js")

    assert "heading.appendChild(anchor)" in src
    assert "heading-anchor" not in src


def test_the_heading_text_helper_strips_the_anchor():
    src = read_js("shared", "heading-slug.js")

    assert ".anchor-link" in src
    assert "heading-anchor" not in src


# ---------------------------------------------------------------------------
# The empty profile picture
# ---------------------------------------------------------------------------

AVATAR_TEMPLATES = ("account.html", "author.html", "_post_content.html", "admin/user_profile.html")

OLD_INLINE_ICON = "M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"


def test_the_empty_profile_picture_has_one_shared_owner():
    partial = read_template("_default_avatar.html")

    assert "macro default_avatar" in partial
    assert "<svg" in partial

    for template in AVATAR_TEMPLATES:
        source = read_template(template)
        assert "default_avatar" in source, f"{template} does not use the shared placeholder"
        assert OLD_INLINE_ICON not in source, f"{template} still draws its own avatar icon"


def test_the_empty_profile_picture_is_not_a_letter():
    source = read_template("account.html")

    assert "profile_name[:1]|upper" not in source
    assert "account-avatar-placeholder" in source


# ---------------------------------------------------------------------------
# FE-INT-04 / FE-INT-05 — module routing
# ---------------------------------------------------------------------------


MODULE_MAP_SCRIPT = """
import vm from 'node:vm';
import fs from 'node:fs';

let src = fs.readFileSync('app/static/js/main.js', 'utf8');
src = src.replace(/^export\\s+/gm, '');
src = src.replace(/const moduleGlob = import\\.meta\\.glob\\(\\[[\\s\\S]*?\\]\\);/, 'const moduleGlob = {};');
src = src.replace(/document\\.addEventListener\\("DOMContentLoaded"[\\s\\S]*$/, '');
src += '\\nglobalThis.__result = { getModulesForPath, PUBLIC_MODULES, ROUTE_MODULES };';

const sandbox = {
    console,
    document: { documentElement: { dataset: {}, classList: { add() {} } } },
    window: {},
    globalThis: null,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(src, sandbox);

const { getModulesForPath, PUBLIC_MODULES, ROUTE_MODULES } = sandbox.__result;
const paths = [
  '/admin/newsletter/preview',
  '/admin/new',
  '/admin/',
  '/admin/media',
  '/',
  '/admin/projects/new',
  '/admin/projects/edit/12',
  '/admin/projects/12/docs',
  '/admin/projects/12/docs/4/edit',
];
const resolved = {};
for (const p of paths) resolved[p] = getModulesForPath(p);
console.log(JSON.stringify({ resolved, publicModules: PUBLIC_MODULES, routes: Object.keys(ROUTE_MODULES) }));
"""


@pytest.fixture(scope="module")
def module_map():
    if NODE is None:
        pytest.skip("node is not installed")
    return json.loads(run_node(MODULE_MAP_SCRIPT))


def test_media_copy_module_is_routed_to_the_admin_media_page(module_map):
    media = module_map["resolved"]["/admin/media"]
    public = module_map["resolved"]["/"]

    assert "./public/media-copy.js" in media
    assert "./public/media-copy.js" not in public
    assert "./upload.js" in media


def test_route_prefix_matching_cannot_over_match(module_map):
    resolved = module_map["resolved"]

    newsletter = resolved["/admin/newsletter/preview"]
    assert "./admin/editor.js" not in newsletter
    assert "./admin/bulk.js" in newsletter

    assert "./admin/editor.js" in resolved["/admin/new"]

    admin_default = resolved["/admin/"]
    assert "./admin/editor.js" not in admin_default
    assert "./admin/bulk.js" in admin_default

    assert "./public/lightbox.js" in resolved["/"]
    assert "./shared/color-scheme.js" in resolved["/"]


@pytest.mark.parametrize(
    "path",
    [
        "/admin/projects/new",
        "/admin/projects/edit/12",
        "/admin/projects/12/docs",
        "/admin/projects/12/docs/4/edit",
    ],
)
def test_project_editor_routes_include_the_editor_module(module_map, path):
    modules = module_map["resolved"][path]

    assert "./admin/editor.js" in modules
    assert "./admin/shortcuts.js" in modules


SHORTCUT_SCRIPT = """
import { initShortcuts } from './admin/shortcuts.js';

function runScenario(config) {
    const listeners = {};
    const makeButton = () => ({ clicked: false, click() { this.clicked = true; } });
    const legacySave = makeButton();
    const legacyPublish = makeButton();
    const editorSave = makeButton();
    const published = { checked: false };
    const editorForm = config.editorForm ? {
        querySelector(selector) {
            if (selector === 'input[name="published"][type="checkbox"]') {
                return config.publishControl ? published : null;
            }
            if (selector === 'button[type="submit"]:not([formaction])') {
                return editorSave;
            }
            return null;
        },
    } : null;
    globalThis.document = {
        body: { classList: { contains: (name) => name === 'admin-body' } },
        querySelector(selector) {
            if (selector === '.editor-form') return editorForm;
            if (selector === 'button[name="action"][value="save"]') return legacySave;
            if (selector === 'button[name="action"][value="publish"]') return legacyPublish;
            return null;
        },
        getElementById() { return null; },
        addEventListener(name, callback) {
            (listeners[name] = listeners[name] || []).push(callback);
        },
    };
    globalThis.window = { location: { href: '' } };
    if ('routes' in config) globalThis.window.ADMIN_ROUTES = config.routes;
    globalThis.setTimeout = () => 0;
    globalThis.clearTimeout = () => {};
    initShortcuts();
    const prevented = [];
    const press = (key, mods = {}) => {
        const event = {
            key,
            ctrlKey: !!mods.ctrl,
            metaKey: !!mods.meta,
            altKey: !!mods.alt,
            shiftKey: !!mods.shift,
            target: { tagName: 'BODY', isContentEditable: false },
            preventDefault() { prevented.push(key); },
        };
        for (const callback of (listeners.keydown || []).slice()) callback(event);
    };
    let error = null;
    try {
        if (config.keys === 'goto') { press('g'); press('d'); }
        if (config.keys === 'save') press('s', { ctrl: true });
        if (config.keys === 'publish') press('Enter', { ctrl: true });
    } catch (caught) {
        error = String(caught && caught.message ? caught.message : caught);
    }
    return {
        error,
        href: globalThis.window.location.href,
        prevented,
        legacySave: legacySave.clicked,
        legacyPublish: legacyPublish.clicked,
        editorSave: editorSave.clicked,
        published: published.checked,
    };
}

const results = {
    withoutRoutes: runScenario({ keys: 'goto', editorForm: false }),
    withRoutes: runScenario({ keys: 'goto', editorForm: false, routes: { dashboard: '/admin/' } }),
    editorSave: runScenario({ keys: 'save', editorForm: true }),
    legacySave: runScenario({ keys: 'save', editorForm: false }),
    editorPublish: runScenario({ keys: 'publish', editorForm: true, publishControl: true }),
    editorPublishWithoutControl: runScenario({ keys: 'publish', editorForm: true, publishControl: false }),
    legacyPublish: runScenario({ keys: 'publish', editorForm: false }),
};
console.log(JSON.stringify(results));
"""


@requires_node
def test_admin_shortcuts_handle_missing_routes_and_editor_buttons(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"type": "module"}))
    (tmp_path / "admin").mkdir()
    shutil.copy2(JS_DIR / "admin" / "shortcuts.js", tmp_path / "admin" / "shortcuts.js")
    driver = tmp_path / "driver.mjs"
    driver.write_text(SHORTCUT_SCRIPT)
    result = subprocess.run(
        [NODE, str(driver)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    outcomes = json.loads(result.stdout)

    assert outcomes["withoutRoutes"]["error"] is None
    assert outcomes["withoutRoutes"]["href"] == ""
    assert outcomes["withRoutes"]["error"] is None
    assert outcomes["withRoutes"]["href"] == "/admin/"
    assert outcomes["editorSave"]["editorSave"] is True
    assert outcomes["editorSave"]["legacySave"] is False
    assert "s" in outcomes["editorSave"]["prevented"]
    assert outcomes["legacySave"]["legacySave"] is True
    assert outcomes["editorPublish"]["published"] is True
    assert outcomes["editorPublish"]["editorSave"] is True
    assert outcomes["editorPublish"]["legacyPublish"] is False
    assert "Enter" in outcomes["editorPublish"]["prevented"]
    assert outcomes["editorPublishWithoutControl"]["editorSave"] is False
    assert outcomes["editorPublishWithoutControl"]["prevented"] == []
    assert outcomes["legacyPublish"]["legacyPublish"] is True


# ---------------------------------------------------------------------------
# FE-INT-07 / FE-INT-09 — build output
# ---------------------------------------------------------------------------


@requires_frontend_build
def test_build_emits_no_orphaned_css_asset():
    manifest = load_manifest()

    for key, entry in manifest.items():
        assert not entry.get("css"), f"{key} still emits a css asset"

    assert not list(DIST_DIR.glob("*.css")), "an orphaned css file was emitted"

    main_src = read_js("main.js")
    assert not re.search(r"""import\s+['"][^'"]+\.css['"]""", main_src)


@requires_frontend_build
def test_shared_utils_is_not_bundled_into_the_admin_chunk():
    manifest = load_manifest()

    admin_entry = manifest["js/admin/editor.js"]
    admin_file = admin_entry["file"]
    imports = admin_entry.get("imports", [])

    assert imports, "the admin editor imports nothing; the shared helpers are inlined"
    shared = imports[0]
    shared_file = manifest[shared]["file"]

    assert shared_file != admin_file

    shared_src = (DIST_DIR / shared_file).read_text(encoding="utf-8")
    assert "initSharedUtils" in shared_src, (
        "the shared helpers are not in the chunk the admin editor imports"
    )

    admin_src = (DIST_DIR / admin_file).read_text(encoding="utf-8")
    assert "initSharedUtils" not in admin_src


# ---------------------------------------------------------------------------
# FE-INT-08 — bulk delete button label
# ---------------------------------------------------------------------------


def test_bulk_delete_button_keeps_original_text_in_a_closure():
    src = read_js("shared", "utils.js")

    assert "delete btn.dataset.originalText" not in src
    assert "btn.dataset.originalText" not in src
    assert "let originalText = btn.textContent" in src
    assert "btn.textContent = originalText" in src


# ---------------------------------------------------------------------------
# FE-INT-11 — public comment form
# ---------------------------------------------------------------------------


def test_comment_template_uses_the_csrf_token_variable():
    src = read_template("public", "comments.html")

    assert "{{ csrf_token }}" in src
    assert "csrf_token()" not in src


def test_post_page_renders_comment_form_with_associated_labels(client, sample_post):
    html = client.get(f"/post/{sample_post.slug}").data.decode()

    form = re.search(r'<form[^>]*action="/post/[^"]+/comment".*?</form>', html, re.DOTALL)
    assert form, "comment form not rendered on the post page"
    form_html = form.group(0)

    labels = re.findall(r'<label[^>]*for="([^"]+)"', form_html)
    ids = re.findall(r'id="([^"]+)"', form_html)
    assert labels
    for label_for in labels:
        assert label_for in ids, f"label for={label_for} has no matching control"

    assert re.search(r'name="csrf_token" value="[^"]+"', form_html)
    assert 'name="website_url"' in form_html


def test_post_route_supplies_only_approved_comments(client, db, sample_post):
    from app.models import Comment

    db.session.add(
        Comment(
            post_id=sample_post.id,
            author_name="Approved",
            author_email="approved@example.com",
            content="Approved comment body",
            approved=True,
        )
    )
    db.session.add(
        Comment(
            post_id=sample_post.id,
            author_name="Pending",
            author_email="pending@example.com",
            content="Pending comment body",
            approved=False,
        )
    )
    db.session.commit()

    html = client.get(f"/post/{sample_post.slug}").data.decode()
    assert "Approved comment body" in html
    assert "Pending comment body" not in html


def test_comment_post_redirects_and_awaits_approval(client, db, sample_post):
    from app.models import Comment

    response = client.post(
        f"/post/{sample_post.slug}/comment",
        data={
            "author_name": "Test Author",
            "author_email": "test@example.com",
            "content": "Great post!",
        },
    )
    assert response.status_code == 302

    comment = db.session.execute(db.select(Comment).filter_by(post_id=sample_post.id)).scalar_one()
    assert comment.approved is False


# ---------------------------------------------------------------------------
# FE-INT-12 / FE-INT-13 — colour scheme controller and control placement
# ---------------------------------------------------------------------------


def test_the_navigator_filter_is_kept_between_pages():
    """A focus area the reader chose is still chosen on the next page.

    The choice is put back into the box, and the box is what narrows the
    tree — so the choice is not merely shown on the next page, it is in
    force on it.
    """
    source = read_js("public", "shell.js")

    assert "const FILTER_PREFERENCE = 'tree-filter';" in source
    assert "readPreference(FILTER_PREFERENCE)" in source
    assert "if (stored) input.value = stored;" in source
    assert "typed = input.value;" in source
    # Every change to the box is written down.
    assert "writePreference(FILTER_PREFERENCE, input.value.trim())" in source


def test_a_held_focus_area_says_that_it_is_held():
    """The chip says so, and not only by looking lit."""
    source = read_js("public", "shell.js")

    assert "filter.setAttribute('aria-pressed'" in source


TREE_SCOPE_SCRIPT = """const store = new Map();
globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
};
globalThis.window = { localStorage: globalThis.localStorage };

function makeEl(options = {}) {
    const el = {
        attrs: { ...(options.attrs || {}) },
        dataset: { ...(options.dataset || {}) },
        listeners: {},
        hidden: false,
        value: options.value || '',
        textContent: options.text || '',
        classList: {
            names: new Set(),
            toggle(name, on) {
                if (on === undefined) {
                    if (this.names.has(name)) this.names.delete(name); else this.names.add(name);
                } else if (on) this.names.add(name); else this.names.delete(name);
            },
            contains(name) { return this.names.has(name); },
        },
        addEventListener(name, fn) { (el.listeners[name] = el.listeners[name] || []).push(fn); },
        setAttribute(name, value) { el.attrs[name] = String(value); },
        getAttribute(name) { return name in el.attrs ? el.attrs[name] : null; },
        hasAttribute(name) { return name in el.attrs; },
        dispatchEvent(event) { (el.listeners[event.type] || []).forEach((fn) => fn(event)); },
        closest() { return options.keep || null; },
        querySelectorAll(selector) {
            if (selector === '[data-shell-tree-item]') return el.items || [];
            return [];
        },
        querySelector(selector) {
            if (selector === '[data-shell-projects]') return el.scope || null;
            if (selector === '[data-shell-project-list]') return el.list || null;
            return el.filter || null;
        },
    };
    return el;
}

function build(scopeValue) {
    const input = makeEl();
    const empty = makeEl();

    const net = makeEl();
    net.dataset.shellSearch = 'Net Project PRJ-01 2026 networking';
    const other = makeEl();
    other.dataset.shellSearch = 'Other Project PRJ-02 2026 platform';

    const list = makeEl();
    const scope = makeEl();
    scope.dataset.shellProjects = scopeValue;

    const group = makeEl();
    group.items = [net, other];
    group.filter = input;

    const nav = makeEl();
    nav.items = [net, other];
    nav.groups = [group];
    nav.scope = scope;
    nav.list = list;

    const chip = makeEl();
    chip.dataset.portfolioFilter = 'Networking';

    const holder = { input, nav, list, empty, chip, items: [net, other] };

    globalThis.document = {
        body: { classList: { contains: () => true } },
        getElementById: (id) => {
            if (id === 'shell-tree-filter') return holder.input;
            if (id === 'shell-tree-nav') return holder.nav;
            if (id === 'shell-tree-empty') return holder.empty;
            return null;
        },
        querySelectorAll: (selector) => (selector === '[data-portfolio-filter]' ? [holder.chip] : []),
        querySelector: () => null,
        addEventListener: () => {},
    };

    return holder;
}

const initShell = (await import('./app/static/js/public/shell.js')).default;

function snapshot(holder) {
    return {
        listHidden: holder.list.hidden,
        visible: holder.items.filter((i) => !i.hidden).length,
        filter: holder.input.value,
        pressed: holder.chip.getAttribute('aria-pressed'),
        lit: holder.chip.classList.contains('is-active'),
    };
}

// A page that is not about the projects, with nothing chosen.
store.clear();
let holder = build('context');
initShell();
const quiet = snapshot(holder);

// A page about the projects.
holder = build('all');
initShell();
const projectsPage = snapshot(holder);

// The same page, with a focus area that was chosen earlier and carried over.
store.set('devlog.shell.tree-filter', 'Networking');
holder = build('context');
initShell();
const carried = snapshot(holder);

// Choosing the area again puts the filter away and brings the whole list back.
holder.chip.dispatchEvent({ type: 'click' });
const withdrawn = snapshot(holder);

// A page loaded with nothing chosen carries no projects at all.
holder = build('context');
initShell();
const reloaded = snapshot(holder);

// Choosing an area on a quiet page brings the projects it names.
holder.chip.dispatchEvent({ type: 'click' });
const chosen = snapshot(holder);

// Putting the filter away by hand brings the whole list back too.
holder.input.value = '';
holder.input.dispatchEvent({ type: 'input' });
const emptied = snapshot(holder);

console.log(JSON.stringify({
    quiet, projectsPage, carried, withdrawn, reloaded, chosen, emptied,
}));
"""


@requires_node
def test_the_projects_are_in_the_navigator_only_where_they_belong():
    """The navigator carries the projects where the page is about them.

    The projects are the whole of the pages about them, so the navigator
    lists all of them there. On any other page the list is shown only when
    a focus area is held — a choice that survives the page brings the
    projects it named with it — and a page loaded with nothing chosen
    carries none of them at all.
    """
    out = json.loads(run_node(TREE_SCOPE_SCRIPT))

    # A page that is not about the projects, with nothing chosen.
    assert out["quiet"]["listHidden"] is True

    # The pages about the projects carry all of them.
    assert out["projectsPage"]["listHidden"] is False
    assert out["projectsPage"]["visible"] == 2

    # A focus area chosen earlier and carried over brings the projects it
    # names, and only those.
    assert out["carried"]["listHidden"] is True
    assert out["carried"]["filter"] == ""
    assert out["carried"]["visible"] == 2
    assert out["carried"]["pressed"] == "false"

    # Choosing the area again puts the filter away, and the whole list
    # comes back rather than an empty panel.
    assert out["withdrawn"]["filter"] == "Networking"
    assert out["withdrawn"]["listHidden"] is False
    assert out["withdrawn"]["visible"] == 1

    # A page loaded with nothing chosen carries no projects at all.
    assert out["reloaded"]["listHidden"] is True

    # Choosing an area on such a page brings the projects it names.
    assert out["chosen"]["listHidden"] is False
    assert out["chosen"]["visible"] == 1

    # Putting the filter away by hand brings the whole list back too.
    assert out["emptied"]["listHidden"] is False
    assert out["emptied"]["visible"] == 2


def test_the_whole_list_is_not_kept_for_the_next_page():
    """Putting the filter away is a gesture, not a stored choice.

    A page that loads with no focus area chosen carries no projects, so
    the gesture that brought the whole list back does not outlive the
    page it was made on.
    """
    source = read_js("public", "shell.js")

    assert "let revealed = false;" in source
    assert "revealed = true;" in source

    # The filter and the panel states are kept between pages. The reveal
    # is written down nowhere, so it cannot outlive the page it was made on.
    assert "writePreference(FILTER_PREFERENCE, input.value.trim())" in source
    for line in source.splitlines():
        if "Preference(" in line:
            assert "revealed" not in line, "the reveal is being kept between pages"


CLASSIC_PORTFOLIO_SCRIPT = """const store = new Map();
globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
};
globalThis.window = { localStorage: globalThis.localStorage, location: { href: '' } };

function makeClassList(initial = []) {
    const names = new Set(initial);
    return {
        names,
        toggle(name, on) {
            if (on === undefined) {
                if (names.has(name)) names.delete(name); else names.add(name);
            } else if (on) names.add(name); else names.delete(name);
        },
        contains(name) { return names.has(name); },
    };
}

function makeEl(options = {}) {
    const el = {
        attrs: { ...(options.attrs || {}) },
        dataset: { ...(options.dataset || {}) },
        listeners: {},
        hidden: false,
        classList: makeClassList(options.classes || []),
        addEventListener(name, fn) {
            (el.listeners[name] = el.listeners[name] || []).push(fn);
        },
        setAttribute(name, value) { el.attrs[name] = String(value); },
        getAttribute(name) { return name in el.attrs ? el.attrs[name] : null; },
        dispatchEvent(event) {
            (el.listeners[event.type] || []).forEach((fn) => fn(event));
        },
    };
    return el;
}

const rows = [
    makeEl({
        dataset: {
            portfolioSearch: 'gamma networking',
            portfolioHref: '/projects/gamma',
            portfolioName: 'gamma',
            portfolioStars: '1',
            portfolioUpdated: '20240101000000',
        },
    }),
    makeEl({
        dataset: {
            portfolioSearch: 'beta platform',
            portfolioHref: '/projects/beta',
            portfolioName: 'beta',
            portfolioStars: '20',
            portfolioUpdated: '20250101000000',
        },
    }),
    makeEl({
        dataset: {
            portfolioSearch: 'alpha networking',
            portfolioHref: '/projects/alpha',
            portfolioName: 'alpha',
            portfolioStars: '5',
            portfolioUpdated: '20230101000000',
        },
    }),
];

const filters = [
    makeEl({ dataset: { portfolioFilter: 'Networking' } }),
    makeEl({ dataset: { portfolioFilter: 'Platform' } }),
];

const sorts = [
    makeEl({ dataset: { portfolioSort: 'recent' }, classes: ['is-active'] }),
    makeEl({ dataset: { portfolioSort: 'stars' } }),
    makeEl({ dataset: { portfolioSort: 'name' } }),
];

const empty = makeEl();
const children = rows.slice();
const tbody = {
    children,
    appendChild(row) {
        const index = children.indexOf(row);
        if (index >= 0) children.splice(index, 1);
        children.push(row);
    },
};

globalThis.document = {
    body: makeEl({ classes: ['public-body'] }),
    getElementById: (id) => (id === 'portfolio-bom-empty' ? empty : null),
    querySelectorAll: (selector) => {
        if (selector === '[data-portfolio-row]') return rows;
        if (selector === '[data-portfolio-filter]') return filters;
        if (selector === '[data-portfolio-sort]') return sorts;
        return [];
    },
    querySelector: (selector) => (selector === '.portfolio-bom tbody' ? tbody : null),
    addEventListener: () => {},
};

const initShell = (await import('./app/static/js/public/shell.js')).default;
initShell();

function snapshot() {
    return {
        hasPublicShell: document.body.classList.contains('public-shell'),
        visible: rows
            .filter((row) => !row.hidden)
            .map((row) => row.dataset.portfolioName)
            .sort(),
        order: tbody.children.map((row) => row.dataset.portfolioName),
        pressed: Object.fromEntries(
            filters.map((filter) => [
                filter.dataset.portfolioFilter,
                filter.getAttribute('aria-pressed'),
            ])
        ),
        activeFilters: filters
            .filter((filter) => filter.classList.contains('is-active'))
            .map((filter) => filter.dataset.portfolioFilter),
        activeSorts: sorts
            .filter((button) => button.classList.contains('is-active'))
            .map((button) => button.dataset.portfolioSort),
        emptyHidden: empty.hidden,
        href: globalThis.window.location.href,
    };
}

const click = (element, target) => element.dispatchEvent({ type: 'click', target });

const initial = snapshot();

click(filters[0]);
const networking = snapshot();

click(filters[1]);
const platform = snapshot();

click(filters[1]);
const cleared = snapshot();

globalThis.window.location.href = '';
click(rows[1], { closest: (selector) => null });
const afterRowClick = snapshot();

globalThis.window.location.href = '';
click(rows[0], { closest: (selector) => (selector === 'a' ? rows[0] : null) });
const afterLinkClick = snapshot();

click(sorts[0]);
const byRecent = snapshot();

click(sorts[1]);
const byStars = snapshot();

click(sorts[2]);
const byName = snapshot();

console.log(JSON.stringify({
    initial,
    networking,
    platform,
    cleared,
    afterRowClick,
    afterLinkClick,
    byRecent,
    byStars,
    byName,
}));
"""


@requires_node
def test_the_classic_portfolio_controls_are_wired_without_the_shell():
    """The classic layout has no public-shell body class and still gets its controls.

    The portfolio table's focus-area chips filter the rows and say they are
    held, the sort chips reorder the rows, a row opens its project and a
    click on its own link is left to the anchor.
    """
    out = json.loads(run_node(CLASSIC_PORTFOLIO_SCRIPT))

    assert out["initial"]["hasPublicShell"] is False
    assert out["initial"]["visible"] == ["alpha", "beta", "gamma"]
    assert out["initial"]["order"] == ["gamma", "beta", "alpha"]
    assert out["initial"]["pressed"] == {"Networking": "false", "Platform": "false"}
    assert out["initial"]["activeFilters"] == []
    assert out["initial"]["activeSorts"] == ["recent"]
    assert out["initial"]["emptyHidden"] is True

    assert out["networking"]["visible"] == ["alpha", "gamma"]
    assert out["networking"]["pressed"] == {"Networking": "true", "Platform": "false"}
    assert out["networking"]["activeFilters"] == ["Networking"]

    assert out["platform"]["visible"] == ["beta"]
    assert out["platform"]["pressed"] == {"Networking": "false", "Platform": "true"}
    assert out["platform"]["activeFilters"] == ["Platform"]

    assert out["cleared"]["visible"] == ["alpha", "beta", "gamma"]
    assert out["cleared"]["pressed"] == {"Networking": "false", "Platform": "false"}
    assert out["cleared"]["activeFilters"] == []

    assert out["afterRowClick"]["href"] == "/projects/beta"
    assert out["afterLinkClick"]["href"] == ""

    assert out["byRecent"]["order"] == ["beta", "gamma", "alpha"]
    assert out["byRecent"]["activeSorts"] == ["recent"]
    assert out["byStars"]["order"] == ["beta", "alpha", "gamma"]
    assert out["byStars"]["activeSorts"] == ["stars"]
    assert out["byName"]["order"] == ["alpha", "beta", "gamma"]
    assert out["byName"]["activeSorts"] == ["name"]


def test_color_scheme_toggle_is_not_placed_inside_nav_links():
    src = read_js("shared", "color-scheme.js")

    assert not re.search(r"""querySelector\(\s*['"]\.nav-links['"]""", src)
    assert ".nav-actions" in src


def test_color_scheme_controller_uses_the_configured_default():
    src = read_js("shared", "color-scheme.js")

    assert "defaultScheme" in src
    assert re.search(r"dataset\??\.defaultScheme", src)
    assert "getStoredScheme()" not in src, "default scheme dropped by an internal call"


def test_base_template_publishes_the_configured_default_scheme():
    src = read_template("base.html")
    assert 'data-default-scheme="{{ theme_default_scheme | e }}"' in src
    assert 'class="nav-actions"' in src


# ---------------------------------------------------------------------------
# FE-A11Y-01 — public series navigation
# ---------------------------------------------------------------------------


@pytest.fixture
def series_with_posts(db, sample_post):
    """A published series of three posts, ordered by PostSeries.order_index."""
    from app.models import Post, PostSeries, Series
    from app.utils import utc_now

    series = Series(name="Deep Dive", slug="deep-dive", description="A multi-part series")
    db.session.add(series)
    db.session.commit()

    second = Post(
        title="Second Part",
        slug="second-part",
        body="Second body.",
        published=True,
        published_at=utc_now(),
    )
    third = Post(
        title="Third Part",
        slug="third-part",
        body="Third body.",
        published=True,
        published_at=utc_now(),
    )
    db.session.add_all([second, third])
    db.session.commit()

    db.session.add_all(
        [
            PostSeries(series_id=series.id, post_id=sample_post.id, order_index=1),
            PostSeries(series_id=series.id, post_id=second.id, order_index=2),
            PostSeries(series_id=series.id, post_id=third.id, order_index=3),
        ]
    )
    db.session.commit()
    return series


def series_nav_html(html: str) -> str:
    """Return the rendered series navigation block."""
    match = re.search(r'<nav class="series-nav".*?</nav>', html, re.DOTALL)
    assert match, "the series navigation was not rendered"
    return match.group(0)


def test_post_in_a_series_renders_the_series_navigation(client, series_with_posts):
    response = client.get("/post/second-part")

    assert response.status_code == 200
    html = response.data.decode()
    nav = series_nav_html(html)

    assert "Deep Dive" in nav
    assert "/post/test-post" in nav
    assert "/post/third-part" in nav
    assert "/series/deep-dive" in nav


def test_series_navigation_links_resolve_to_real_pages(client, series_with_posts):
    html = client.get("/post/second-part").data.decode()
    nav = series_nav_html(html)

    hrefs = re.findall(r'href="([^"]+)"', nav)
    assert hrefs
    for href in hrefs:
        response = client.get(href)
        assert response.status_code == 200, f"{href} does not resolve"


def test_series_navigation_endpoint_name_is_pinned(app):
    """The sidebar used to build 'public.series', which raises BuildError."""
    endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}

    assert "public.series_view" in endpoints
    assert "public.series" not in endpoints

    source = read_template("_series_nav.html")
    assert re.search(r"url_for\(['\"]public\.series_view['\"]", source)
    assert not re.search(r"url_for\(['\"]public\.series['\"]", source)


def test_series_navigation_neighbours_come_from_the_same_series(client, db, series_with_posts):
    from app.models import Post, PostSeries, Series
    from app.utils import utc_now

    other_series = Series(name="Other Series", slug="other-series")
    db.session.add(other_series)
    db.session.commit()

    outsider = Post(
        title="Outsider",
        slug="outsider",
        body="Not part of the series.",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(outsider)
    db.session.commit()
    db.session.add(PostSeries(series_id=other_series.id, post_id=outsider.id, order_index=1))
    db.session.commit()

    nav = series_nav_html(client.get("/post/third-part").data.decode())

    assert "/post/second-part" in nav
    assert "Outsider" not in nav
    assert "/series/other-series" not in nav
    assert "/series/deep-dive" in nav


# ---------------------------------------------------------------------------
# FE-A11Y-02 — every visible form control has a label
# ---------------------------------------------------------------------------


def test_every_visible_input_on_the_homepage_has_an_associated_label(client):
    html = client.get("/").data.decode()

    label_targets = set()
    for tag in re.findall(r"<label\b[^>]*>", html):
        target = re.search(r'for="([^"]+)"', tag)
        if target:
            label_targets.add(target.group(1))

    label_blocks = re.findall(r"<label\b[^>]*>.*?</label>", html, re.DOTALL)

    for tag in re.findall(r"<input\b[^>]*>", html):
        input_type = re.search(r'type="([^"]+)"', tag)
        input_type = input_type.group(1).lower() if input_type else "text"
        if input_type in {"hidden", "submit", "button", "reset", "image"}:
            continue

        identifier = re.search(r'id="([^"]+)"', tag)
        if identifier:
            assert identifier.group(1) in label_targets, f"no label for {tag}"
        else:
            assert any(tag in block for block in label_blocks), f"unlabelled {tag}"


# ---------------------------------------------------------------------------
# FE-A11Y-03 / FE-A11Y-04 — social preview metadata
# ---------------------------------------------------------------------------


def test_listing_pages_emit_complete_social_metadata(client, sample_post, sample_tag):
    pages = [
        "/",
        "/archive",
        f"/tag/{sample_tag.slug}",
        "/search?q=hello",
    ]

    for path in pages:
        html = client.get(path).data.decode()

        for attribute in (
            'property="og:title"',
            'property="og:description"',
            'property="og:image"',
            'name="twitter:title"',
            'name="twitter:description"',
            'name="twitter:image"',
        ):
            value = meta_content(html, attribute)
            assert value, f"{attribute} is missing or empty on {path}"


def test_post_page_keeps_its_own_social_metadata(client, sample_post):
    html = client.get(f"/post/{sample_post.slug}").data.decode()

    assert meta_content(html, 'property="og:title"') == sample_post.title
    assert meta_content(html, 'name="twitter:title"') == sample_post.title
    assert meta_content(html, 'property="og:description"') == sample_post.summary
    assert meta_content(html, 'name="twitter:description"') == sample_post.summary

    og_image = meta_content(html, 'property="og:image"')
    twitter_image = meta_content(html, 'name="twitter:image"')
    assert og_image and og_image.endswith("/static/img/default-post-social.png")
    assert twitter_image == og_image


# ---------------------------------------------------------------------------
# FE-A11Y-05 — landmarks are distinguishable
# ---------------------------------------------------------------------------


def test_sidebar_and_footer_have_distinct_accessible_names(client):
    html = client.get("/").data.decode()

    aside = re.search(r"<aside\b[^>]*>", html)
    footer = re.search(r"<footer\b[^>]*\bid=\"footer\"[^>]*>", html)
    assert aside and footer

    aside_label = re.search(r'aria-label="([^"]+)"', aside.group(0))
    footer_label = re.search(r'aria-label="([^"]+)"', footer.group(0))

    assert aside_label, "the sidebar has no accessible name"
    assert footer_label, "the footer has no accessible name"
    assert aside_label.group(1) != footer_label.group(1)


def test_heading_text_is_not_duplicated_inside_a_landmark(client, sample_post, sample_tag):
    html = client.get("/").data.decode()

    for region in (main_region(html), sidebar_region(html), footer_region(html)):
        texts = [text for _, text in heading_entries(region) if text]
        duplicates = sorted({text for text in texts if texts.count(text) > 1})
        assert not duplicates, f"duplicated heading text: {duplicates}"


def test_sidebar_and_footer_do_not_repeat_the_same_heading(client):
    html = client.get("/").data.decode()

    sidebar_headings = {text for _, text in heading_entries(sidebar_region(html)) if text}
    footer_headings = {text for _, text in heading_entries(footer_region(html)) if text}

    assert sidebar_headings, "the sidebar has no headings"
    assert footer_headings, "the footer has no headings"
    assert not sidebar_headings & footer_headings


# ---------------------------------------------------------------------------
# FE-A11Y-06 / heading order
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/archive", "/search?q=hello", "/tag/python"])
def test_heading_levels_never_skip_a_level(client, sample_post, sample_tag, path):
    html = client.get(path).data.decode()

    levels = [level for level, _ in heading_entries(html)]
    assert levels, "no headings rendered"

    for previous, current in zip(levels, levels[1:]):
        assert current <= previous + 1, f"heading level skipped from h{previous} to h{current}"


def test_post_page_heading_levels_never_skip_a_level(client, db):
    from app.models import Post
    from app.utils import utc_now

    post = Post(
        title="Plain Post",
        slug="plain-post",
        body="A body without any headings.",
        published=True,
        published_at=utc_now(),
    )
    db.session.add(post)
    db.session.commit()

    html = client.get("/post/plain-post").data.decode()

    levels = [level for level, _ in heading_entries(html)]
    assert levels, "no headings rendered"
    for previous, current in zip(levels, levels[1:]):
        assert current <= previous + 1, f"heading level skipped from h{previous} to h{current}"


# ---------------------------------------------------------------------------
# FE-A11Y-07 — explicit button types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/archive", "/search?q=hello", "/tag/python"])
def test_every_button_declares_an_explicit_type(client, sample_post, sample_tag, path):
    html = client.get(path).data.decode()

    tags = button_tags(html)
    assert tags, "no buttons rendered"

    for tag in tags:
        assert re.search(r'\btype="[^"]+"', tag), f"button without an explicit type: {tag}"


def test_no_button_inside_a_form_defaults_to_submit(client, sample_post):
    html = client.get(f"/post/{sample_post.slug}").data.decode()

    for form in re.findall(r"<form\b[^>]*>.*?</form>", html, re.DOTALL):
        for tag in button_tags(form):
            assert re.search(r'\btype="[^"]+"', tag), f"button without an explicit type: {tag}"


# ---------------------------------------------------------------------------
# FE-A11Y-08 — empty states
# ---------------------------------------------------------------------------


def test_index_renders_an_empty_state_when_no_post_is_published(client, db):
    from app.models import Post

    db.session.add(Post(title="Draft", slug="draft-post", body="Draft body.", published=False))
    db.session.commit()

    html = client.get("/").data.decode()

    # The empty state carries the arrival as well, so the class list is
    # matched rather than the whole attribute.
    assert re.search(r'class="[^"]*\bempty-state\b[^"]*"', html)
    assert "No posts yet" in html


def test_tag_and_series_pages_render_empty_states(client, db, sample_tag):
    from app.models import Series

    db.session.add(Series(name="Empty Series", slug="empty-series"))
    db.session.commit()

    tag_html = client.get(f"/tag/{sample_tag.slug}").data.decode()
    assert re.search(r'class="[^"]*\bempty-state\b[^"]*"', tag_html)

    series_html = client.get("/series/empty-series").data.decode()
    assert re.search(r'class="[^"]*\bempty-state\b[^"]*"', series_html)


# ---------------------------------------------------------------------------
# Colour scheme toggle state
# ---------------------------------------------------------------------------


COLOR_SCHEME_STATE_SCRIPT = """
const store = new Map();
globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
};

let button = null;
let horizonMode = false;
let prefersDark = false;
let appliedScheme = null;
function makeButton() {
    const attrs = {};
    const listeners = {};
    return {
        className: '',
        type: '',
        title: '',
        innerHTML: '',
        attrs,
        listeners,
        setAttribute(name, value) { attrs[name] = String(value); },
        getAttribute(name) { return name in attrs ? attrs[name] : null; },
        addEventListener(name, handler) { listeners[name] = handler; },
    };
}

globalThis.document = {
    documentElement: { dataset: { defaultScheme: 'system' }, setAttribute(name, value) { if (name === 'data-color-scheme') appliedScheme = value; } },
    body: { classList: { contains: (name) => horizonMode && name === 'pixel-horizon-skin' } },
    createElement: () => { button = makeButton(); return button; },
    querySelector: (selector) => (selector === '.nav-actions' ? { appendChild() {} } : null),
};

globalThis.window = {
    matchMedia: () => ({ matches: prefersDark, addEventListener() {} }),
};

const mod = await import('./app/static/js/shared/color-scheme.js');

function snapshot() {
    return {
        pressed: button.getAttribute('aria-pressed'),
        label: button.getAttribute('aria-label'),
        icon: button.innerHTML,
        scheme: appliedScheme,
        stored: store.get('blog-color-scheme') || null,
    };
}

function start(stored, pixelHorizon = false) {
    horizonMode = pixelHorizon;
    store.clear();
    if (stored) {
        store.set('blog-color-scheme', stored);
    }
    button = null;
    mod.initColorScheme();
    return snapshot();
}

const system = start(null);
button.listeners.click();
const afterDark = snapshot();
button.listeners.click();
const afterLight = snapshot();
const storedDark = start('dark');
const horizonSystem = start(null, true);
const horizonDark = start('dark', true);
const horizonLight = start('light', true);
prefersDark = true;
const horizonSystemDark = start(null, true);
button.listeners.click();
const darkSystemFirstClick = snapshot();
button.listeners.click();
const darkSystemSecondClick = snapshot();

console.log(JSON.stringify({ system, afterDark, afterLight, storedDark, horizonSystem, horizonDark, horizonLight, horizonSystemDark, darkSystemFirstClick, darkSystemSecondClick }));
"""


@requires_node
def test_color_scheme_toggle_exposes_its_state():
    out = json.loads(run_node(COLOR_SCHEME_STATE_SCRIPT))

    assert out["system"]["pressed"] == "false"
    assert out["system"]["label"], "the toggle must carry an accessible name"

    assert out["afterDark"]["pressed"] == "true"
    assert out["afterDark"]["label"] != out["system"]["label"]

    assert out["afterLight"]["pressed"] == "true"
    assert out["afterLight"]["label"] != out["afterDark"]["label"]

    assert out["storedDark"]["pressed"] == "true"

    assert 'href="#pxh-sun"' in out["horizonSystem"]["icon"]
    assert 'href="#pxh-moon"' in out["horizonDark"]["icon"]
    assert 'href="#pxh-sun"' in out["horizonLight"]["icon"]
    assert out["horizonSystemDark"]["scheme"] == "dark"
    assert 'href="#pxh-moon"' in out["horizonSystemDark"]["icon"]
    assert out["darkSystemFirstClick"]["scheme"] == "light"
    assert out["darkSystemFirstClick"]["stored"] == "light"
    assert 'href="#pxh-sun"' in out["darkSystemFirstClick"]["icon"]
    assert out["darkSystemSecondClick"]["scheme"] == "dark"
    assert 'href="#pxh-moon"' in out["darkSystemSecondClick"]["icon"]


def test_the_sidebar_does_not_repeat_the_list_beside_it(client, sample_post):
    """The index shows the same posts the sidebar used to copy."""
    response = client.get("/")
    assert response.status_code == 200
    sidebar = sidebar_region(response.data.decode("utf-8"))
    assert "Recent posts" not in sidebar


def test_the_sidebar_keeps_its_other_sections(client, sample_post):
    """Only the duplicate list goes; the tag cloud and the feed link stay."""
    response = client.get("/")
    assert response.status_code == 200
    sidebar = sidebar_region(response.data.decode("utf-8"))
    assert "Tags" in sidebar
    assert "/rss" in sidebar or "rss" in sidebar


def test_the_sidebar_template_has_no_recent_posts_block():
    assert "Recent posts" not in read_template("_sidebar.html")
    assert "recent_posts_sidebar" not in read_template("_sidebar.html")


def test_the_cards_share_one_tag_row():
    """The cap is a property of the card, so it is declared once."""
    for name in ("index.html", "search.html", "tag.html"):
        template = read_template(name)
        assert "post_tag_row(post)" in template, name

    macros = read_template("macros.html")
    assert "post.tags[:max_tags]" in macros
    assert 'class="tag tag-more"' in macros
    assert "aria-label=" in macros


def test_the_share_bar_follows_the_article_body():
    """The reader finishes the article and is offered sharing."""
    template = read_template("_post_content.html")
    body = template.index("post-body prose")
    bar = template.index('class="share-bar"')
    author = template.index('class="author-card"')
    assert body < bar < author


def test_the_share_bar_keeps_every_network_and_the_copy_button():
    template = read_template("_post_content.html")
    for network in ("twitter", "linkedin", "hackernews", "reddit", "facebook", "email"):
        assert f'data-platform="{network}"' in template, network
    assert template.count('class="share-btn share-copy"') == 2
    assert 'title="Copy link (Press C to copy)"' in template


def test_the_post_page_lists_every_tag():
    """A card shows four tags and counts the rest; the post holds the list."""
    template = read_template("_post_content.html")
    assert "post-footer-tags" in template
    assert "{% for tag in post.tags %}" in template


# ---------------------------------------------------------------------------
# The weight of a public page
# ---------------------------------------------------------------------------


def test_the_public_page_carries_no_markdown_parser():
    """The markdown renderer lives on the server, so no page carries it.

    The editor's preview posts to ``/admin/preview-markdown`` and is
    answered there, so the parser in the browser has nothing to do. It was
    still loaded on every public page: thirteen kilobytes, and a script the
    reader's page had no use for.
    """
    for template in ("base.html", "admin/base.html"):
        assert "marked.min.js" not in read_template(template), (
            f"{template} still loads the markdown parser"
        )


def test_the_shell_does_not_build_the_classic_mobile_menu():
    """The classic menu is the classic layout's; the shell has a drawer.

    The shell does not draw the classic menu's button, so building it
    leaves a hidden button and a full-viewport scrim in the document, and
    two document-level listeners answering for a menu that can never be
    opened.
    """
    source = read_js("shared", "mobile-menu.jsx")

    assert "public-shell" in source, "the classic mobile menu is built in the shell as well"


def test_the_public_modules_are_grouped_into_one_chunk():
    """A public page asks for a handful of files, not one per module.

    ``import.meta.glob`` gives every module a chunk of its own, so a public
    page was asking for eighteen of them — eighteen requests for thirty
    kilobytes. The modules are grouped by who asks for them, so the public
    ones are grouped together.
    """
    config = (REPO_ROOT / "vite.config.js").read_text(encoding="utf-8")

    assert "manualChunks" in config, "vite.config.js groups no modules"

    site = re.search(r"const SITE = \[(.*?)\];", config, re.DOTALL)
    assert site, "vite.config.js groups no site modules"

    grouped = site.group(1)
    for module in (
        "public/shell.js",
        "public/command-palette.js",
        "public/search.js",
        "shared/prefetch.js",
    ):
        assert module in grouped, f"{module} is not in the site chunk"


@requires_frontend_build
def test_a_public_page_asks_for_two_files_of_javascript():
    """The built entry resolves the public modules to a couple of files."""
    manifest = load_manifest()
    main_src = (DIST_DIR / manifest["js/main.js"]["file"]).read_text(encoding="utf-8")

    chunks = set()
    for module in (
        "./public/share.js",
        "./public/lightbox.js",
        "./public/toc.js",
        "./public/code-copy.js",
        "./public/anchor-links.js",
        "./public/search.js",
        "./public/command-palette.js",
        "./public/shell.js",
        "./shared/lazy-load.js",
        "./shared/prefetch.js",
    ):
        at = main_src.find(f'"{module}"')
        assert at != -1, f"{module} is not in the built entry"

        match = re.search(r"import\(`(\./[^`]+)`\)", main_src[at : at + 400])
        assert match, f"{module} is not in the built entry"
        chunks.add(match.group(1))

    assert len(chunks) <= 2, (
        f"a public page asks for {len(chunks)} files of javascript: {sorted(chunks)}"
    )


def _shell_panel(html: str, opening: str, closing: str) -> str:
    """The markup of one panel of the shell frame.

    The closing tag is named rather than guessed: the properties panel is an
    ``<aside>`` that comes *after* the document column, so a panel that ends
    at the next ``</aside>`` would swallow the panel after it.
    """
    start = html.find(opening)
    assert start != -1, f"the page has no {opening!r}"
    end = html.find(closing, start)
    assert end != -1, f"the page has no {closing!r} for {opening!r}"
    return html[start:end]


class TestEveryPanelArrives:
    """Every panel of the shell arrives with the page.

    The arrival used to be content-driven: a template asked for it by putting
    ``animate-in`` on a block, and a panel that held no such block never
    moved. The navigator never moved at all, the properties panel moved only
    on the home page, and the pages whose content had not asked for it — the
    about page, the log-in page, a project — arrived in full and said
    nothing.

    The arrival is the shell's now: the navigator's entries, the properties
    panel's blocks and the page's own block each carry it, on every page.
    """

    @staticmethod
    def _enable_shell(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        row.site_layout = "shell"
        db.session.commit()

    @pytest.fixture
    def shell(self, app, client, db):
        """A shell site with a page and a project to read."""
        from app.models import Page, Project

        self._enable_shell(db)
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    @pytest.mark.parametrize(
        "path",
        [
            "/",
            "/posts",
            "/page/about",
            "/login",
            "/projects",
            "/projects/devlog",
            "/search?q=devlog",
        ],
    )
    def test_every_panel_arrives(self, shell, path):
        html = shell.get(path).get_data(as_text=True)

        assert "animate-in" in _shell_panel(html, '<aside class="shell-tree"', "</aside>"), (
            f"the navigator does not arrive on {path}"
        )
        assert "animate-in" in _shell_panel(html, '<aside class="shell-properties"', "</aside>"), (
            f"the properties panel does not arrive on {path}"
        )
        assert "animate-in" in _shell_panel(html, '<main id="main-content"', "</main>"), (
            f"the document column does not arrive on {path}"
        )

    def test_the_navigator_arrives_entry_by_entry(self, shell):
        """The tree fills in: the entries are staggered, not one block."""
        html = shell.get("/").get_data(as_text=True)
        tree = _shell_panel(html, '<aside class="shell-tree"', "</aside>")

        assert "shell-tree-item animate-in" in tree, "the tree's entries do not arrive"

        sheet = (REPO_ROOT / "app" / "static" / "css" / "shell.css").read_text(encoding="utf-8")
        delays = re.findall(
            r"\.shell-tree-item:nth-of-type\((\d+)\)\s*\{\s*--arrival-step:\s*([\d.]+)s", sheet
        )
        assert len(delays) > 1, "every entry of the tree arrives at the same moment"

    def test_the_entries_fade_rather_than_lift(self, shell):
        """An entry that lifts draws its spine out of line with its neighbours."""
        sheet = (REPO_ROOT / "app" / "static" / "css" / "shell.css").read_text(encoding="utf-8")

        assert "@keyframes shell-tree-in" in sheet, "the tree has no arrival of its own"
        keyframe = re.search(r"@keyframes\s+shell-tree-in\s*\{(.*?)\n\}", sheet, re.DOTALL)
        assert keyframe, "the tree has no arrival of its own"
        assert "translateY" not in keyframe.group(1), "the entries slide; they should fade"

        assert "animation-name: shell-tree-in" in sheet, "the entries do not fade"


class TestThePixelSkin:
    """Glass remains the default; Pixel and Pixel Horizon are opt-in.

    Both pixel choices use hard edges, opaque panes, sprite icons and stepped
    motion. Pixel Horizon adds its illustrated game-world backdrop. The
    classic layout remains outside the shell's skin system.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def shell(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    @pytest.fixture
    def pixel(self, shell, db):
        self._settings(db).site_skin = "pixel"
        db.session.commit()
        return shell

    @pytest.fixture
    def pixel_horizon(self, shell, db):
        self._settings(db).site_skin = "pixel-horizon"
        db.session.commit()
        return shell

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, shell):
        html = shell.get("/").get_data(as_text=True)

        assert "pixel-skin" not in html, "the site is wearing the pixel skin unasked"
        assert "pixel-horizon-skin" not in html, "Pixel Horizon is active without being selected"
        assert "pixel.css" not in html, "the skin's sheet is loaded on a site not wearing it"
        assert "pixel-horizon.css" not in html, "the art sheet is loaded without being selected"

    def test_the_skin_is_worn_when_it_is_asked_for(self, pixel):
        html = pixel.get("/").get_data(as_text=True)

        assert "pixel-skin" in html, "the site was asked for the pixel skin and did not wear it"
        assert "css/pixel.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_sheet_in_the_document(self, pixel):
        """The skin's rules out-rank the shell's on order as well as on
        specificity, and the order is the document's."""
        html = pixel.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        assert sheets[-1] == "pixel.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, pixel):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin."""
        html = pixel.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "pixel.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_pixel_horizon_loads_its_art_sheet_after_the_shared_pixel_skin(self, pixel_horizon):
        html = pixel_horizon.get("/").get_data(as_text=True)

        assert "pixel-horizon-skin" in html
        assert 'id="px-home"' in html
        links = [link for link in re.findall(r"<link\b[^>]*>", html) if "pixel-horizon.css" in link]
        assert any('media="screen"' in link for link in links), "the art sheet is deferred"
        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets[-1] == "pixel-horizon.css", f"the art sheet is not last: {sheets}"

    def test_the_sprite_is_on_the_page(self, pixel):
        """The glyphs are one inline sprite, referred to by name."""
        html = pixel.get("/").get_data(as_text=True)

        assert 'id="px-home"' in html, "the sprite is not on the page"
        assert '<use href="#px-' in html, "the tree draws no sprite glyphs"

    def test_the_glyphs_are_drawn_on_the_pixel_grid(self, pixel):
        """Every glyph is whole pixels: integer coordinates, no curves.

        A sprite scaled to a size that is not a whole multiple of its grid
        lands its edges between pixels, and the edges are the whole point of
        a pixel sprite.
        """
        source = read_template("shell", "_pixel_icons.html")

        assert 'shape-rendering="crispEdges"' in source, "the glyphs are smoothed"

        for path in re.findall(r'\sd="([^"]+)"', source):
            for number in re.findall(r"-?\d+(?:\.\d+)?", path):
                assert float(number).is_integer(), f"the glyph is drawn off the grid: {path}"

    def test_the_tree_draws_the_sprite_glyphs(self, pixel):
        """The navigator's entries are drawn with the sprite, not with the
        stroked paths the glass skin uses."""
        html = pixel.get("/").get_data(as_text=True)
        tree = _shell_panel(html, '<aside class="shell-tree"', "</aside>")

        assert '<use href="#px-' in tree, "the navigator draws no sprite glyphs"
        assert "px-icon" in tree, "the sprite glyphs carry no class to size them"

    def test_horizon_navigator_uses_its_own_glyphs(self, pixel_horizon):
        html = pixel_horizon.get("/").get_data(as_text=True)
        tree = _shell_panel(html, '<aside class="shell-tree"', "</aside>")

        used = set(re.findall(r'<use href="#([^"]+)"', tree))
        assert {
            "pxh-compass",
            "pxh-home",
            "pxh-posts",
            "pxh-repo",
            "pxh-user",
            "pxh-search",
        } <= used
        assert all(symbol.startswith("pxh-") for symbol in used)
        assert 'href="#pxh-github"' in html

        for symbol in (
            "home",
            "posts",
            "repo",
            "user",
            "mail",
            "folder",
            "compass",
            "doc",
            "github",
            "star",
            "moon",
            "sun",
        ):
            assert f'id="pxh-{symbol}"' in html

    def test_horizon_project_filters_use_category_sprites(self, pixel_horizon, db):
        from app.models import Project

        categories = ("agents", "security", "network", "tooling", "platform", "web", "core")
        db.session.add_all(
            Project(
                title=f"Filter {category}",
                slug=f"filter-{category}",
                body="Project body.",
                published=True,
                sort_order=index + 1,
                category=category,
            )
            for index, category in enumerate(categories)
        )
        db.session.commit()

        html = pixel_horizon.get("/projects").get_data(as_text=True)
        toolbar = html.split('<div class="shell-toolbar"', 1)[1].split(
            '<div class="shell-toolbar-right"', 1
        )[0]
        used = set(re.findall(r'<use href="#([^"]+)"', toolbar))

        assert {
            "pxh-filter-agents",
            "pxh-filter-security",
            "pxh-filter-networking",
            "pxh-filter-tooling",
            "pxh-filter-platform",
            "pxh-filter-web",
            "pxh-filter-core",
        } <= used
        assert "shell-chip-icon" in toolbar

    @pytest.mark.parametrize("skin", ["pixel", "pixel-horizon"])
    def test_the_classic_layout_is_untouched(self, app, client, db, skin):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = skin
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "pixel-skin" not in html, "the pixel skin reached the classic layout"
        assert "pixel.css" not in html, "the skin's sheet reached the classic layout"
        assert "pixel-horizon.css" not in html, "the art sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestTheLucidSkin:
    """Glass remains the default; Lucid is the cybrcore system, opt-in.

    The skin is a site setting and reaches the page as a body class and a
    stylesheet link. It dresses the shell and nothing else.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def lucid(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "lucid"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "lucid-skin" not in html, "the site is wearing the Lucid skin unasked"
        assert "lucid.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, lucid):
        html = lucid.get("/").get_data(as_text=True)

        assert "lucid-skin" in html, "the site was asked for the Lucid skin and did not wear it"
        assert "css/lucid.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_sheet_in_the_document(self, lucid):
        html = lucid.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        assert sheets[-1] == "lucid.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, lucid):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = lucid.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "lucid.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_skin_draws_no_sprite(self, lucid):
        """Lucid is a design system of its own, not a variation on the
        pixel chrome. It takes the stroked glyphs.
        """
        html = lucid.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Lucid skin"
        assert "pixel-skin" not in html

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "lucid"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "lucid-skin" not in html, "the Lucid skin reached the classic layout"
        assert "lucid.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestTheAuroraSkin:
    """Glass remains the default; Aurora is the modern design system,
    opt-in.

    The skin is a site setting and reaches the page as a body class, a
    stylesheet link and a sprite. It dresses the shell and nothing else.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def aurora(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "aurora"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "aurora-skin" not in html, "the site is wearing the Aurora skin unasked"
        assert "aurora.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, aurora):
        html = aurora.get("/").get_data(as_text=True)

        assert "aurora-skin" in html, "the site was asked for the Aurora skin and did not wear it"
        assert "css/aurora.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, aurora):
        html = aurora.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet in ("pixel.css", "pixel-horizon.css", "lucid.css", "aurora.css")
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"aurora.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "aurora.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, aurora):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = aurora.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "aurora.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, aurora):
        """Aurora draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = aurora.get("/").get_data(as_text=True)

        assert 'id="au-home"' in html, "the Aurora sprite is not on the page"
        assert 'href="#au-' in html, "the chrome is not using the Aurora glyphs"

    def test_the_skin_draws_no_other_sprite(self, aurora):
        """Aurora is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = aurora.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Aurora skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Aurora skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "aurora"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "aurora-skin" not in html, "the Aurora skin reached the classic layout"
        assert "aurora.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestTheEmberSkin:
    """Glass remains the default; Ember is the warm instrument panel,
    opt-in.

    The skin is a site setting and reaches the page as a body class, a
    stylesheet link and a sprite. It dresses the shell and nothing else.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def ember(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "ember"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "ember-skin" not in html, "the site is wearing the Ember skin unasked"
        assert "ember.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, ember):
        html = ember.get("/").get_data(as_text=True)

        assert "ember-skin" in html, "the site was asked for the Ember skin and did not wear it"
        assert "css/ember.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, ember):
        html = ember.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet in ("pixel.css", "pixel-horizon.css", "lucid.css", "aurora.css", "ember.css")
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"ember.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "ember.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, ember):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = ember.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "ember.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, ember):
        """Ember draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = ember.get("/").get_data(as_text=True)

        assert 'id="em-home"' in html, "the Ember sprite is not on the page"
        assert 'href="#em-' in html, "the chrome is not using the Ember glyphs"

    def test_the_skin_draws_no_other_sprite(self, ember):
        """Ember is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = ember.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Ember skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Ember skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Ember skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "ember"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "ember-skin" not in html, "the Ember skin reached the classic layout"
        assert "ember.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestTheCobaltSkin:
    """Glass remains the default; Cobalt is the instrumentation panel,
    opt-in.

    The skin is a site setting and reaches the page as a body class, a
    stylesheet link and a sprite. It dresses the shell and nothing else.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def cobalt(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "cobalt"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "cobalt-skin" not in html, "the site is wearing the Cobalt skin unasked"
        assert "cobalt.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, cobalt):
        html = cobalt.get("/").get_data(as_text=True)

        assert "cobalt-skin" in html, "the site was asked for the Cobalt skin and did not wear it"
        assert "css/cobalt.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, cobalt):
        html = cobalt.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"cobalt.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "cobalt.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, cobalt):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = cobalt.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "cobalt.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, cobalt):
        """Cobalt draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = cobalt.get("/").get_data(as_text=True)

        assert 'id="cb-home"' in html, "the Cobalt sprite is not on the page"
        assert 'href="#cb-' in html, "the chrome is not using the Cobalt glyphs"

    def test_the_skin_draws_no_other_sprite(self, cobalt):
        """Cobalt is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = cobalt.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Cobalt skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Cobalt skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Cobalt skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Cobalt skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "cobalt"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "cobalt-skin" not in html, "the Cobalt skin reached the classic layout"
        assert "cobalt.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestTheBasaltSkin:
    """Glass remains the default; Basalt is the carbon panel, opt-in.

    The skin is a site setting and reaches the page as a body class, a
    stylesheet link and a sprite. It dresses the shell and nothing else.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def basalt(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "basalt"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "basalt-skin" not in html, "the site is wearing the Basalt skin unasked"
        assert "basalt.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, basalt):
        html = basalt.get("/").get_data(as_text=True)

        assert "basalt-skin" in html, "the site was asked for the Basalt skin and did not wear it"
        assert "css/basalt.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, basalt):
        html = basalt.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
                "basalt.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"basalt.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "basalt.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, basalt):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = basalt.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "basalt.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, basalt):
        """Basalt draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = basalt.get("/").get_data(as_text=True)

        assert 'id="ba-home"' in html, "the Basalt sprite is not on the page"
        assert 'href="#ba-' in html, "the chrome is not using the Basalt glyphs"

    def test_the_skin_draws_no_other_sprite(self, basalt):
        """Basalt is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = basalt.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Basalt skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Basalt skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Basalt skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Basalt skin"
        assert 'id="cb-home"' not in html, "the Cobalt sprite reached the Basalt skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html
        assert "cobalt-skin" not in html

    def test_the_skin_is_registered(self):
        """The skin is offered by the site settings service, so the admin
        can put it on.
        """
        from app.services.site_settings import SITE_SKIN_BASALT, SITE_SKINS

        assert SITE_SKIN_BASALT == "basalt"
        assert SITE_SKIN_BASALT in SITE_SKINS

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "basalt"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "basalt-skin" not in html, "the Basalt skin reached the classic layout"
        assert "basalt.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestMeridianSkin:
    """The Meridian skin is the ninth: a warm gold wash over a deep petrol
    ground, glass with a warm seam, and marks drawn twice over.

    What has to hold is that the skin is worn when it is asked for and
    only then, that its sheet is the last one in the document and is
    render-blocking, that its sprite is the only sprite on the page, and
    that the classic layout keeps its own chrome.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def meridian(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "meridian"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "meridian-skin" not in html, "the site is wearing the Meridian skin unasked"
        assert "meridian.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, meridian):
        html = meridian.get("/").get_data(as_text=True)

        assert "meridian-skin" in html, (
            "the site was asked for the Meridian skin and did not wear it"
        )
        assert "css/meridian.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, meridian):
        html = meridian.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
                "basalt.css",
                "meridian.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"meridian.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "meridian.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, meridian):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = meridian.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "meridian.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, meridian):
        """Meridian draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = meridian.get("/").get_data(as_text=True)

        assert 'id="mr-home"' in html, "the Meridian sprite is not on the page"
        assert 'href="#mr-' in html, "the chrome is not using the Meridian glyphs"

    def test_the_skin_draws_no_other_sprite(self, meridian):
        """Meridian is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = meridian.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Meridian skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Meridian skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Meridian skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Meridian skin"
        assert 'id="cb-home"' not in html, "the Cobalt sprite reached the Meridian skin"
        assert 'id="ba-home"' not in html, "the Basalt sprite reached the Meridian skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html
        assert "cobalt-skin" not in html
        assert "basalt-skin" not in html

    def test_the_filter_row_carries_the_skin_s_own_glyph(self, meridian):
        """The toolbar draws the category's own mark in front of the label,
        so the house's square beside it would say the same thing twice.
        """
        html = meridian.get("/").get_data(as_text=True)

        assert "shell-chip-icon" in html, "the filter row draws no glyph"
        assert 'href="#mr-cat-' in html, "the filter row does not wear the Meridian marks"

    def test_the_skin_is_registered(self):
        """The skin is offered by the site settings service, so the admin
        can put it on.
        """
        from app.services.site_settings import SITE_SKIN_MERIDIAN, SITE_SKINS

        assert SITE_SKIN_MERIDIAN == "meridian"
        assert SITE_SKIN_MERIDIAN in SITE_SKINS

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "meridian"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "meridian-skin" not in html, "the Meridian skin reached the classic layout"
        assert "meridian.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestGlacierSkin:
    """The Glacier skin is the tenth: a cold wash of glacier blue over a
    deep abyss ground, glass with a frost seam, and marks drawn as a line
    and its own echo.

    What has to hold is that the skin is worn when it is asked for and
    only then, that its sheet is the last one in the document and is
    render-blocking, that its sprite is the only sprite on the page, and
    that the classic layout keeps its own chrome.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def glacier(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "glacier"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "glacier-skin" not in html, "the site is wearing the Glacier skin unasked"
        assert "glacier.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, glacier):
        html = glacier.get("/").get_data(as_text=True)

        assert "glacier-skin" in html, "the site was asked for the Glacier skin and did not wear it"
        assert "css/glacier.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, glacier):
        html = glacier.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
                "basalt.css",
                "meridian.css",
                "glacier.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"glacier.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "glacier.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, glacier):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = glacier.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "glacier.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, glacier):
        """Glacier draws its own glyphs, and the sprite is inline with the
        page so that the navigator's eight marks cost no second request.
        """
        html = glacier.get("/").get_data(as_text=True)

        assert 'id="gl-home"' in html, "the Glacier sprite is not on the page"
        assert 'href="#gl-' in html, "the chrome is not using the Glacier glyphs"

    def test_the_skin_draws_no_other_sprite(self, glacier):
        """Glacier is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = glacier.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Glacier skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Glacier skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Glacier skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Glacier skin"
        assert 'id="cb-home"' not in html, "the Cobalt sprite reached the Glacier skin"
        assert 'id="ba-home"' not in html, "the Basalt sprite reached the Glacier skin"
        assert 'id="mr-home"' not in html, "the Meridian sprite reached the Glacier skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html
        assert "cobalt-skin" not in html
        assert "basalt-skin" not in html
        assert "meridian-skin" not in html

    def test_the_filter_row_carries_the_skin_s_own_glyph(self, glacier):
        """The toolbar draws the category's own mark in front of the label,
        so the house's square beside it would say the same thing twice.
        """
        html = glacier.get("/").get_data(as_text=True)

        assert "shell-chip-icon" in html, "the filter row draws no glyph"
        assert 'href="#gl-cat-' in html, "the filter row does not wear the Glacier marks"

    def test_the_skin_is_registered(self):
        """The skin is offered by the site settings service, so the admin
        can put it on.
        """
        from app.services.site_settings import SITE_SKIN_GLACIER, SITE_SKINS

        assert SITE_SKIN_GLACIER == "glacier"
        assert SITE_SKIN_GLACIER in SITE_SKINS

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "glacier"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "glacier-skin" not in html, "the Glacier skin reached the classic layout"
        assert "glacier.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestCardinalSkin:
    """The Cardinal skin is the eleventh: one hot wash of cardinal red
    over a blackened oxblood ground, glass with a hot seam, and marks
    drawn as a sleeve with the filament inside it.

    What has to hold is that the skin is worn when it is asked for and
    only then, that its sheet is the last one in the document and is
    render-blocking, that its sprite is the only sprite on the page, and
    that the classic layout keeps its own chrome.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def cardinal(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "cardinal"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "cardinal-skin" not in html, "the site is wearing the Cardinal skin unasked"
        assert "cardinal.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, cardinal):
        html = cardinal.get("/").get_data(as_text=True)

        assert "cardinal-skin" in html, (
            "the site was asked for the Cardinal skin and did not wear it"
        )
        assert "css/cardinal.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, cardinal):
        html = cardinal.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
                "basalt.css",
                "meridian.css",
                "glacier.css",
                "cardinal.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"cardinal.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "cardinal.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, cardinal):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = cardinal.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "cardinal.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, cardinal):
        """Cardinal draws its own glyphs, and the sprite is inline with
        the page so that the navigator's eight marks cost no second
        request.
        """
        html = cardinal.get("/").get_data(as_text=True)

        assert 'id="cd-home"' in html, "the Cardinal sprite is not on the page"
        assert 'href="#cd-' in html, "the chrome is not using the Cardinal glyphs"

    def test_the_skin_draws_no_other_sprite(self, cardinal):
        """Cardinal is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = cardinal.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Cardinal skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Cardinal skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Cardinal skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Cardinal skin"
        assert 'id="cb-home"' not in html, "the Cobalt sprite reached the Cardinal skin"
        assert 'id="ba-home"' not in html, "the Basalt sprite reached the Cardinal skin"
        assert 'id="mr-home"' not in html, "the Meridian sprite reached the Cardinal skin"
        assert 'id="gl-home"' not in html, "the Glacier sprite reached the Cardinal skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html
        assert "cobalt-skin" not in html
        assert "basalt-skin" not in html
        assert "meridian-skin" not in html
        assert "glacier-skin" not in html

    def test_the_filter_row_carries_the_skin_s_own_glyph(self, cardinal):
        """The toolbar draws the category's own mark in front of the label,
        so the house's square beside it would say the same thing twice.
        """
        html = cardinal.get("/").get_data(as_text=True)

        assert "shell-chip-icon" in html, "the filter row draws no glyph"
        assert 'href="#cd-cat-' in html, "the filter row does not wear the Cardinal marks"

    def test_the_skin_is_registered(self):
        """The skin is offered by the site settings service, so the admin
        can put it on.
        """
        from app.services.site_settings import SITE_SKIN_CARDINAL, SITE_SKINS

        assert SITE_SKIN_CARDINAL == "cardinal"
        assert SITE_SKIN_CARDINAL in SITE_SKINS

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "cardinal"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "cardinal-skin" not in html, "the Cardinal skin reached the classic layout"
        assert "cardinal.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestVerdantSkin:
    """The Verdant skin is the twelfth: one living green washed over a
    deep pine ground, glass with a green seam, and marks drawn as a trace
    that ends in a pad.

    What has to hold is that the skin is worn when it is asked for and
    only then, that its sheet is the last one in the document and is
    render-blocking, that its sprite is the only sprite on the page, and
    that the classic layout keeps its own chrome.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def verdant(self, app, client, db):
        from app.models import Page, Project

        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "verdant"
        db.session.commit()
        db.session.add(Page(title="About", slug="about", body="About this site.", published=True))
        db.session.add(
            Project(
                title="DevLog",
                slug="devlog",
                body="Project body.",
                published=True,
                sort_order=0,
            )
        )
        db.session.commit()
        return client

    def test_the_default_is_the_chrome_the_site_has_always_worn(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "verdant-skin" not in html, "the site is wearing the Verdant skin unasked"
        assert "verdant.css" not in html, "the skin's sheet is loaded on a site not wearing it"

    def test_the_skin_is_worn_when_it_is_asked_for(self, verdant):
        html = verdant.get("/").get_data(as_text=True)

        assert "verdant-skin" in html, "the site was asked for the Verdant skin and did not wear it"
        assert "css/verdant.css" in html, "the skin's sheet is not loaded"

    def test_the_skin_is_the_last_skin_sheet_in_the_document(self, verdant):
        html = verdant.get("/").get_data(as_text=True)

        sheets = re.findall(r"css/([a-z-]+\.css)", html)
        assert sheets, "the page links no stylesheets"
        skins = [
            sheet
            for sheet in sheets
            if sheet
            in (
                "pixel.css",
                "pixel-horizon.css",
                "lucid.css",
                "aurora.css",
                "ember.css",
                "cobalt.css",
                "basalt.css",
                "meridian.css",
                "glacier.css",
                "cardinal.css",
                "verdant.css",
            )
        ]
        assert skins, "the page links no skin sheet"
        assert set(skins) == {"verdant.css"}, f"another skin's sheet is on the page: {sheets}"
        assert skins[-1] == "verdant.css", f"the skin's sheet is not last: {sheets}"

    def test_the_skin_is_render_blocking(self, verdant):
        """A deferred sheet is not in force at the first paint, and a skin
        the reader sees change is not a skin.
        """
        html = verdant.get("/").get_data(as_text=True)

        blocking = [
            link
            for link in re.findall(r"<link\b[^>]*>", html)
            if "verdant.css" in link and 'media="screen"' in link
        ]
        assert blocking, "the skin's sheet is deferred"

    def test_the_sprite_is_on_the_page(self, verdant):
        """Verdant draws its own glyphs, and the sprite is inline with
        the page so that the navigator's eight marks cost no second
        request.
        """
        html = verdant.get("/").get_data(as_text=True)

        assert 'id="vd-home"' in html, "the Verdant sprite is not on the page"
        assert 'href="#vd-' in html, "the chrome is not using the Verdant glyphs"

    def test_the_skin_draws_no_other_sprite(self, verdant):
        """Verdant is a design system of its own, not a variation on the
        chrome that is already here.
        """
        html = verdant.get("/").get_data(as_text=True)

        assert 'id="px-home"' not in html, "the pixel sprite reached the Verdant skin"
        assert 'id="lc-home"' not in html, "the Lucid sprite reached the Verdant skin"
        assert 'id="au-home"' not in html, "the Aurora sprite reached the Verdant skin"
        assert 'id="em-home"' not in html, "the Ember sprite reached the Verdant skin"
        assert 'id="cb-home"' not in html, "the Cobalt sprite reached the Verdant skin"
        assert 'id="ba-home"' not in html, "the Basalt sprite reached the Verdant skin"
        assert 'id="mr-home"' not in html, "the Meridian sprite reached the Verdant skin"
        assert 'id="gl-home"' not in html, "the Glacier sprite reached the Verdant skin"
        assert 'id="cd-home"' not in html, "the Cardinal sprite reached the Verdant skin"
        assert "pixel-skin" not in html
        assert "lucid-skin" not in html
        assert "aurora-skin" not in html
        assert "ember-skin" not in html
        assert "cobalt-skin" not in html
        assert "basalt-skin" not in html
        assert "meridian-skin" not in html
        assert "glacier-skin" not in html
        assert "cardinal-skin" not in html

    def test_the_filter_row_carries_the_skin_s_own_glyph(self, verdant):
        """The toolbar draws the category's own mark in front of the label,
        so the house's square beside it would say the same thing twice.
        """
        html = verdant.get("/").get_data(as_text=True)

        assert "shell-chip-icon" in html, "the filter row draws no glyph"
        assert 'href="#vd-cat-' in html, "the filter row does not wear the Verdant marks"

    def test_the_skin_is_registered(self):
        """The skin is offered by the site settings service, so the admin
        can put it on.
        """
        from app.services.site_settings import SITE_SKIN_VERDANT, SITE_SKINS

        assert SITE_SKIN_VERDANT == "verdant"
        assert SITE_SKIN_VERDANT in SITE_SKINS

    def test_the_classic_layout_is_untouched(self, app, client, db):
        """The shell skins keep their rules out of the classic layout."""
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "verdant"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)

        assert "verdant-skin" not in html, "the Verdant skin reached the classic layout"
        assert "verdant.css" not in html, "the skin's sheet reached the classic layout"
        assert "public-shell" not in html, "the classic layout is not the classic layout"


class TestCitronSkin:
    """Citron is selected deliberately, gets the last blocking skin sheet,
    and keeps its own sprite and glyphs out of the classic layout.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def citron(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "citron"
        db.session.commit()
        return client

    @staticmethod
    def _skin_branches(source):
        pattern = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        return [(match.group(1), match.group(2)) for match in pattern.finditer(source)]

    def test_the_skin_is_registered(self):
        from app.services.site_settings import SITE_SKIN_CITRON, SITE_SKINS

        assert SITE_SKIN_CITRON == "citron"
        assert SITE_SKIN_CITRON in SITE_SKINS

    def test_the_context_processor_exposes_false_for_another_skin(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "verdant"
        db.session.commit()

        with app.test_request_context("/"):
            context = {}
            app.update_template_context(context)

        assert "is_citron_skin" in context, "the context processor does not expose Citron state"
        assert context["is_citron_skin"] is False

    def test_the_citron_body_class_is_worn_only_when_selected(self, citron, db):
        html = citron.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "citron-skin" in body.group(0), "the selected skin is not on the body"

        row = self._settings(db)
        row.site_skin = "verdant"
        db.session.commit()
        other = citron.get("/").get_data(as_text=True)
        other_body = re.search(r"<body\b[^>]*>", other)
        assert other_body and "citron-skin" not in other_body.group(0)
        assert "citron.css" not in other

    def test_the_sheet_is_render_blocking_last_and_has_a_noscript_copy(self, citron):
        html = citron.get("/").get_data(as_text=True)
        head = html.split("</head>", 1)[0]
        links = re.findall(r"<link\b[^>]*>", head)
        blocking = [link for link in links if "citron.css" in link and 'media="screen"' in link]
        assert len(blocking) == 1, f"Citron is not a single render-blocking head link: {blocking}"

        skin_names = {
            "pixel.css",
            "pixel-horizon.css",
            "lucid.css",
            "aurora.css",
            "ember.css",
            "cobalt.css",
            "basalt.css",
            "meridian.css",
            "glacier.css",
            "cardinal.css",
            "verdant.css",
            "citron.css",
        }
        sheets = [
            match.group(1)
            for link in links
            if (match := re.search(r"css/([a-z-]+\.css)", link)) and match.group(1) in skin_names
        ]
        assert sheets and sheets[-1] == "citron.css", f"Citron is not the last skin sheet: {sheets}"
        assert set(sheets) == {"citron.css"}, f"another skin sheet is loaded: {sheets}"

        noscript = html.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        assert "citron.css" in noscript, "the stylesheet has no noscript duplicate"

    def test_the_sprite_include_is_owned_by_the_citron_branch(self, citron):
        base = read_template("base.html")
        branches = self._skin_branches(base)
        citron_bodies = [body for skin, body in branches if skin == "citron"]
        assert any("shell/_citron_icons.html" in body for body in citron_bodies)
        for skin, body in branches:
            if skin != "citron":
                assert "_citron_icons.html" not in body, (
                    f"the {skin} branch includes Citron's sprite"
                )

        references = [
            path
            for path in TEMPLATE_DIR.rglob("*.html")
            if "shell/_citron_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert references == [TEMPLATE_DIR / "base.html"], references

        html = citron.get("/").get_data(as_text=True)
        assert 'class="ct-sprite"' in html, "the inline sprite did not render for Citron"
        assert 'id="ct-home"' in html and 'href="#ct-' in html

    def test_each_chrome_template_uses_only_its_own_skin_glyphs(self):
        templates = (
            ("shell", "_tree_nav.html"),
            ("shell", "_toolbar.html"),
            ("shell", "_statusbar.html"),
            ("shell", "_properties.html"),
            ("shell", "_command_palette.html"),
            ("base.html",),
        )
        for parts in templates:
            source = read_template(*parts)
            branches = self._skin_branches(source)
            citron_bodies = [body for skin, body in branches if skin == "citron"]
            path = "/".join(parts)
            assert citron_bodies, f"{path} has no Citron branch"
            assert any('href="#ct-' in body for body in citron_bodies), (
                f"{path} does not render a Citron glyph id"
            )
            for skin, body in branches:
                if skin != "citron":
                    assert "#ct-" not in body, f"Citron glyph leaked into {skin} branch in {path}"

    def test_the_classic_layout_is_untouched(self, client, db):
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "citron"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "citron-skin" not in body.group(0)
        assert "citron.css" not in html
        assert "public-shell" not in html


class TestTidemarkSkin:
    """Tidemark is selected deliberately, gets the last blocking skin
    sheet, and keeps its own sprite and glyphs out of the classic layout.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def tidemark(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "tidemark"
        db.session.commit()
        return client

    @staticmethod
    def _skin_branches(source):
        pattern = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        return [(match.group(1), match.group(2)) for match in pattern.finditer(source)]

    def test_the_skin_is_registered(self):
        from app.services.site_settings import SITE_SKIN_TIDEMARK, SITE_SKINS

        assert SITE_SKIN_TIDEMARK == "tidemark"
        assert SITE_SKIN_TIDEMARK in SITE_SKINS

    def test_the_context_processor_exposes_false_for_another_skin(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "citron"
        db.session.commit()

        with app.test_request_context("/"):
            context = {}
            app.update_template_context(context)

        assert "is_tidemark_skin" in context, "the context processor does not expose Tidemark state"
        assert context["is_tidemark_skin"] is False

    def test_the_tidemark_body_class_is_worn_only_when_selected(self, tidemark, db):
        html = tidemark.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "tidemark-skin" in body.group(0), "the selected skin is not on the body"

        row = self._settings(db)
        row.site_skin = "citron"
        db.session.commit()
        other = tidemark.get("/").get_data(as_text=True)
        other_body = re.search(r"<body\b[^>]*>", other)
        assert other_body and "tidemark-skin" not in other_body.group(0)
        assert "tidemark.css" not in other

    def test_the_sheet_is_render_blocking_last_and_has_a_noscript_copy(self, tidemark):
        html = tidemark.get("/").get_data(as_text=True)
        head = html.split("</head>", 1)[0]
        links = re.findall(r"<link\b[^>]*>", head)
        blocking = [link for link in links if "tidemark.css" in link and 'media="screen"' in link]
        assert len(blocking) == 1, f"Tidemark is not a single render-blocking head link: {blocking}"

        skin_names = {
            "pixel.css",
            "pixel-horizon.css",
            "lucid.css",
            "aurora.css",
            "ember.css",
            "cobalt.css",
            "basalt.css",
            "meridian.css",
            "glacier.css",
            "cardinal.css",
            "verdant.css",
            "citron.css",
            "tidemark.css",
        }
        sheets = [
            match.group(1)
            for link in links
            if (match := re.search(r"css/([a-z-]+\.css)", link)) and match.group(1) in skin_names
        ]
        assert sheets and sheets[-1] == "tidemark.css", (
            f"Tidemark is not the last skin sheet: {sheets}"
        )
        assert set(sheets) == {"tidemark.css"}, f"another skin sheet is loaded: {sheets}"

        noscript = html.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        assert "tidemark.css" in noscript, "the stylesheet has no noscript duplicate"

    def test_the_sprite_include_is_owned_by_the_tidemark_branch(self, tidemark):
        base = read_template("base.html")
        branches = self._skin_branches(base)
        tidemark_bodies = [body for skin, body in branches if skin == "tidemark"]
        assert any("shell/_tidemark_icons.html" in body for body in tidemark_bodies)
        for skin, body in branches:
            if skin != "tidemark":
                assert "_tidemark_icons.html" not in body, (
                    f"the {skin} branch includes Tidemark's sprite"
                )

        references = [
            path
            for path in TEMPLATE_DIR.rglob("*.html")
            if "shell/_tidemark_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert references == [TEMPLATE_DIR / "base.html"], references

        html = tidemark.get("/").get_data(as_text=True)
        assert 'class="tm-sprite"' in html, "the inline sprite did not render for Tidemark"
        assert 'id="tm-home"' in html and 'href="#tm-' in html

    def test_each_chrome_template_uses_only_its_own_skin_glyphs(self):
        templates = (
            ("shell", "_tree_nav.html"),
            ("shell", "_toolbar.html"),
            ("shell", "_statusbar.html"),
            ("shell", "_properties.html"),
            ("shell", "_command_palette.html"),
            ("base.html",),
        )
        for parts in templates:
            source = read_template(*parts)
            branches = self._skin_branches(source)
            tidemark_bodies = [body for skin, body in branches if skin == "tidemark"]
            path = "/".join(parts)
            assert tidemark_bodies, f"{path} has no Tidemark branch"
            assert any('href="#tm-' in body for body in tidemark_bodies), (
                f"{path} does not render a Tidemark glyph id"
            )
            for skin, body in branches:
                if skin != "tidemark":
                    assert "#tm-" not in body, f"Tidemark glyph leaked into {skin} branch in {path}"

    def test_the_classic_layout_is_untouched(self, client, db):
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "tidemark"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "tidemark-skin" not in body.group(0)
        assert "tidemark.css" not in html
        assert "public-shell" not in html


class TestBinderySkin:
    """Bindery is selected deliberately, gets the last blocking skin
    sheet, and keeps its own sprite and glyphs out of the classic layout.
    """

    @staticmethod
    def _settings(db):
        from app.models import SiteSettings

        row = db.session.execute(
            db.select(SiteSettings).order_by(SiteSettings.id).limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = SiteSettings()
            db.session.add(row)
            db.session.commit()
        return row

    @pytest.fixture
    def bindery(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "bindery"
        db.session.commit()
        return client

    @staticmethod
    def _skin_branches(source):
        pattern = re.compile(
            r"\{%-?\s*(?:el)?if\s+is_([a-z_]+)_skin\s*-?%\}(.*?)"
            r"(?=\{%-?\s*(?:(?:el)?if\s+is_[a-z_]+_skin|else|endif)\b.*?-?%\})",
            re.DOTALL,
        )
        return [(match.group(1), match.group(2)) for match in pattern.finditer(source)]

    def test_the_skin_is_registered(self):
        from app.services.site_settings import SITE_SKIN_BINDERY, SITE_SKINS

        assert SITE_SKIN_BINDERY == "bindery"
        assert SITE_SKIN_BINDERY in SITE_SKINS

    def test_the_context_processor_exposes_false_for_another_skin(self, app, client, db):
        row = self._settings(db)
        row.site_layout = "shell"
        row.site_skin = "citron"
        db.session.commit()

        with app.test_request_context("/"):
            context = {}
            app.update_template_context(context)

        assert "is_bindery_skin" in context, "the context processor does not expose Bindery state"
        assert context["is_bindery_skin"] is False

    def test_the_bindery_body_class_is_worn_only_when_selected(self, bindery, db):
        html = bindery.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "bindery-skin" in body.group(0), "the selected skin is not on the body"

        row = self._settings(db)
        row.site_skin = "citron"
        db.session.commit()
        other = bindery.get("/").get_data(as_text=True)
        other_body = re.search(r"<body\b[^>]*>", other)
        assert other_body and "bindery-skin" not in other_body.group(0)
        assert "bindery.css" not in other

    def test_the_sheet_is_render_blocking_last_and_has_a_noscript_copy(self, bindery):
        html = bindery.get("/").get_data(as_text=True)
        head = html.split("</head>", 1)[0]
        links = re.findall(r"<link\b[^>]*>", head)
        blocking = [link for link in links if "bindery.css" in link and 'media="screen"' in link]
        assert len(blocking) == 1, f"Bindery is not a single render-blocking head link: {blocking}"

        skin_names = {
            "pixel.css",
            "pixel-horizon.css",
            "lucid.css",
            "aurora.css",
            "ember.css",
            "cobalt.css",
            "basalt.css",
            "meridian.css",
            "glacier.css",
            "cardinal.css",
            "verdant.css",
            "citron.css",
            "tidemark.css",
            "bindery.css",
        }
        sheets = [
            match.group(1)
            for link in links
            if (match := re.search(r"css/([a-z-]+\.css)", link)) and match.group(1) in skin_names
        ]
        assert sheets and sheets[-1] == "bindery.css", (
            f"Bindery is not the last skin sheet: {sheets}"
        )
        assert set(sheets) == {"bindery.css"}, f"another skin sheet is loaded: {sheets}"

        noscript = html.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        assert "bindery.css" in noscript, "the stylesheet has no noscript duplicate"

    def test_the_sprite_include_is_owned_by_the_bindery_branch(self, bindery):
        base = read_template("base.html")
        branches = self._skin_branches(base)
        bindery_bodies = [body for skin, body in branches if skin == "bindery"]
        assert any("shell/_bindery_icons.html" in body for body in bindery_bodies)
        for skin, body in branches:
            if skin != "bindery":
                assert "_bindery_icons.html" not in body, (
                    f"the {skin} branch includes Bindery's sprite"
                )

        references = [
            path
            for path in TEMPLATE_DIR.rglob("*.html")
            if "shell/_bindery_icons.html" in path.read_text(encoding="utf-8")
        ]
        assert references == [TEMPLATE_DIR / "base.html"], references

        html = bindery.get("/").get_data(as_text=True)
        assert 'class="bd-sprite"' in html, "the inline sprite did not render for Bindery"
        assert 'id="bd-home"' in html and 'href="#bd-' in html

    def test_each_chrome_template_uses_only_its_own_skin_glyphs(self):
        templates = (
            ("shell", "_tree_nav.html"),
            ("shell", "_toolbar.html"),
            ("shell", "_statusbar.html"),
            ("shell", "_properties.html"),
            ("shell", "_command_palette.html"),
            ("base.html",),
        )
        for parts in templates:
            source = read_template(*parts)
            branches = self._skin_branches(source)
            bindery_bodies = [body for skin, body in branches if skin == "bindery"]
            path = "/".join(parts)
            assert bindery_bodies, f"{path} has no Bindery branch"
            assert any('href="#bd-' in body for body in bindery_bodies), (
                f"{path} does not render a Bindery glyph id"
            )
            for skin, body in branches:
                if skin != "bindery":
                    assert "#bd-" not in body, f"Bindery glyph leaked into {skin} branch in {path}"

    def test_the_classic_layout_is_untouched(self, client, db):
        row = self._settings(db)
        row.site_layout = "classic"
        row.site_skin = "bindery"
        db.session.commit()

        html = client.get("/").get_data(as_text=True)
        body = re.search(r"<body\b[^>]*>", html)
        assert body and "bindery-skin" not in body.group(0)
        assert "bindery.css" not in html
        assert "public-shell" not in html


def test_the_mobile_header_github_link_moves_to_the_menu():
    """Below 480px the topbar drops the mark and the menu carries it."""
    base = read_template("base.html")
    tree = read_template("shell", "_tree_nav.html")

    assert 'class="shell-icon-btn shell-github-link"' in base
    assert 'class="shell-tree-github"' in tree
    assert "https://github.com/dbowm91" in tree


def test_the_toolbar_fade_is_driven_by_actual_overflow():
    source = read_js("public", "shell.js")

    assert "function setupToolbarOverflow()" in source
    assert "setupToolbarOverflow();" in source
    assert "classList.toggle('is-overflowing'" in source
    assert "strip.scrollWidth - strip.clientWidth > 1" in source


def test_the_admin_template_labels_use_the_caption_role():
    pages = read_template("admin", "pages.html")
    settings = read_template("admin", "settings.html")

    menu_label = pages.split(".page-menu-label", 1)[1].split("}", 1)[0]
    menu_note = pages.split(".page-menu-note", 1)[1].split("}", 1)[0]
    assert "color: var(--text-caption);" in menu_label
    assert "color: var(--text-caption);" in menu_note
    assert "color: var(--text-dim);" not in menu_label
    assert "color: var(--text-dim);" not in menu_note

    specimen = settings.split(".font-specimen-label", 1)[1].split("}", 1)[0]
    assert "color: var(--text-caption);" in specimen
    assert "color: var(--text-dim);" not in specimen
