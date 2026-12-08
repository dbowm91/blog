"""Seed the dev database with the personal project dataset.

The dataset comes from ``portfoliooriginal.zip`` — the standalone static
portfolio that the shell chrome was ported from. ``data.js`` is plain data,
so node evaluates it and the JSON is read from here.

Two things are kept apart on purpose:

* The **prose** — the summary, the detail, the feature list — is curated.
  It is written from the repository README and it is the part a human
  cares about, so it is not machine-generated.

* The **facts** — stars, language, licence, topics, whether the repository
  is archived — are volatile. They are read live from the GitHub API at
  seed time, so the site never quotes a stale number.

The curated project copy lives in ``scripts/project_prose.py``. It is
written from each repository README, preserves stated limits, and may be
re-seeded without rebuilding prose from the older portfolio dataset.

This is a development helper. It is idempotent: a project that already
exists (same slug) is updated rather than duplicated.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORKSPACE = REPO.parent
ZIP_PATH = WORKSPACE / "portfoliooriginal.zip"

# The script lives in scripts/, so the repository root is not on the path yet.
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from project_prose import PROSE  # noqa: E402

# The dataset's categories map onto the CMS landing layouts. The landing
# layout is a presentation choice; the category is the semantic grouping
# the portfolio page presents the work by, and it is carried separately.
CATEGORY_STYLE = {
    "agents": "terminal",
    "security": "showcase",
    "network": "product",
    "tooling": "terminal",
    "platform": "documentation",
    "web": "showcase",
    "core": "minimal",
}

# The GitHub organisations the portfolio draws from.
ORGANISATIONS = ("dbowm91", "eggstack")

# How settled a project is, in the site's vocabulary.
#
# The dataset says it in its own words; the site draws it as one of four
# states on a ladder — stable, beta, alpha, experimental. A project that is
# being worked on actively is not yet settled, so it reads as beta, and one
# that is still research reads as alpha.
STATUS_MAP = {
    "stable": "stable",
    "active": "beta",
    "beta": "beta",
    "research": "alpha",
    "experimental": "experimental",
}

# How long a release answer is trusted before it is read again. The version a
# project shows is the release it is on, so it moves when the repository cuts
# a release, and not before.
RELEASE_CACHE_MAX_AGE = 7 * 24 * 60 * 60

# All public project prose is curated in project_prose.py.

# Projects that are not in the dataset.
#
# The dataset is the portfolio as it stood when the shell was ported from it.
# A repository that has appeared since then is added here instead, with the
# same shape, and the same rule: the prose is written from the repository's
# own README, and the facts are read live from the GitHub API.
#
# ``after`` names the slug an extra project follows. The dataset is grouped
# by category, so a new project joins its own group rather than the end of
# the list.
EXTRA_PROJECTS: list[dict] = [
    {
        "id": "PRJ-36",
        "name": "eggpass",
        "slug": "eggpass",
        "org": "eggstack",
        "category": "tooling",
        "after": "nl-clicalc",
        "lang": "Rust",
        "stars": 0,
        "year": 2026,
        "status": "Active",
        "license": "MIT",
        "topics": ["chatgpt", "cli", "grok", "oauth", "openai", "proxy", "self-hosted"],
        "tagline": "OpenAI-compatible proxy for Grok and ChatGPT",
        "summary": (
            "A lightweight, local, OpenAI-compatible proxy for Grok and "
            "ChatGPT: sign in over OAuth with your own subscription, and the "
            "OpenAI clients on the machine can talk to them with no provider "
            "API key."
        ),
        "detail": (
            "eggpass signs in once and then gets out of the way. The x.ai "
            "sign-in uses the device-code flow — a short code and a URL that "
            "can be approved from any device — so no browser has to run on the "
            "machine, which is also what makes it work over SSH. The ChatGPT "
            "sign-in uses *Sign in with ChatGPT for Open Source*, and "
            "credentials from the official Grok CLI are picked up "
            "automatically.\n\n"
            "It issues the keys its clients use itself: `eggpass key add` "
            "shows one once and stores only a salted hash, and a new key works "
            "on the next request without a restart. `/v1/models` is the union "
            "of the providers you are signed in to, fetched live, so a model "
            "no provider advertises is a 404 rather than a hopeful 200 — and "
            "each entry says what the model can do. Tool calls travel the same "
            "way for both providers, carried into the next turn so the tool's "
            "result has something to attach to."
        ),
        "features": [
            "`eggpass login` signs in over OAuth — device-code for x.ai, or the browser redirect",
            "One binary, `eggpass`, with no runtime dependencies beyond a certificate store",
            "`eggpass key add|list|revoke` issues the client keys and stores only a salted hash",
            "`/v1/models` is the live union of every provider you are signed in to",
            "Chat completions, streaming, the Responses API and tool calls, translated between providers",
            "Every command is idempotent and safe to script from cron",
        ],
        "tech": ["Rust", "OAuth", "OpenAI API", "HTTP"],
        "install": "cargo install eggpass --git https://github.com/eggstack/eggpass",
        "url": "https://github.com/eggstack/eggpass",
    },
]


def load_projects() -> list[dict]:
    """Extract the PROJECTS array from the portfolio dataset."""
    with zipfile.ZipFile(ZIP_PATH) as archive:
        source = archive.read("portfolio/assets/js/data.js").decode("utf-8")

    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as handle:
        handle.write(source)
        handle.write("\nprocess.stdout.write(JSON.stringify(PROJECTS));\n")
        script = handle.name

    try:
        result = subprocess.run(
            ["node", script],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
    finally:
        os.unlink(script)

    return json.loads(result.stdout)


def fetch_github_facts() -> dict[str, dict]:
    """Read the live repository facts for every organisation.

    The API is the authority on stars, language, licence and topics. A
    repository that is not in the response was renamed or removed, and the
    caller is told by its absence.

    The unauthenticated API allows 60 requests an hour, which a couple of
    runs can exhaust. The raw responses are cached under ``data/`` so a
    re-run can still read the facts when the API refuses, and the cache is
    what the facts come from when the API is silent.
    """
    facts: dict[str, dict] = {}
    cache_dir = REPO / "data" / "github-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    silent = False

    for organisation in ORGANISATIONS:
        url = f"https://api.github.com/users/{organisation}/repos?per_page=100&sort=updated"
        cache = cache_dir / f"repos-{organisation}.json"
        repositories = None

        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                repositories = json.loads(response.read().decode("utf-8"))
            cache.write_text(json.dumps(repositories, indent=2), encoding="utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code == 403 and "rate limit" in detail.lower():
                print(f"  warning: the GitHub API rate limit is spent; {organisation} was not read")
            else:
                print(f"  warning: could not read {organisation}: {exc}")
            silent = True
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"  warning: could not read {organisation}: {exc}")
            silent = True

        if repositories is None:
            if cache.exists():
                repositories = json.loads(cache.read_text(encoding="utf-8"))
                print(f"  using the cached facts for {organisation}")
            else:
                continue

        for repository in repositories:
            licence = repository.get("license") or {}
            facts[repository["name"].lower()] = {
                "owner": organisation,
                "stars": int(repository.get("stargazers_count") or 0),
                "language": repository.get("language") or "",
                "license": licence.get("spdx_id") or "",
                "topics": list(repository.get("topics") or []),
                "archived": bool(repository.get("archived")),
                "fork": bool(repository.get("fork")),
                "description": repository.get("description") or "",
                "url": repository.get("html_url") or "",
                "created_at": repository.get("created_at") or "",
            }

    if silent and not facts:
        print("  warning: no repository facts were read from the API and there is")
        print("           no cache to fall back on")

    return facts


def fetch_release_versions(projects: list[dict], facts: dict[str, dict]) -> dict[str, str]:
    """Read the latest release tag for every project that has cut one.

    The version a project shows is the release it is on, so it comes from the
    repository's own releases rather than from the prose. A repository that
    has never cut a release has no version, and the site then says nothing
    about it.

    The unauthenticated API allows 60 requests an hour, so the answers are
    cached under ``data/`` and read from there until they are a week old.
    A run that spends the limit reads what it can and leaves the rest unset.
    """
    versions: dict[str, str] = {}
    cache_dir = REPO / "data" / "github-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    now = time.time()

    for project in projects:
        slug = (project.get("slug") or "").strip().lower()
        name = (project.get("name") or "").strip().lower()
        fact = facts.get(slug) or facts.get(name) or {}
        owner = fact.get("owner") or ""
        if not owner:
            continue

        cache = cache_dir / f"releases-{owner}-{slug}.json"
        releases: object | None = None

        if cache.exists() and now - cache.stat().st_mtime < RELEASE_CACHE_MAX_AGE:
            try:
                releases = json.loads(cache.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                releases = None

        if releases is None:
            url = f"https://api.github.com/repos/{owner}/{slug}/releases?per_page=1"
            request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    releases = json.loads(response.read().decode("utf-8"))
                cache.write_text(json.dumps(releases, indent=2), encoding="utf-8")
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                if exc.code == 403 and "rate limit" in detail.lower():
                    print(
                        "  warning: the GitHub API rate limit is spent; the versions are left alone"
                    )
                    break
                print(f"  warning: could not read the releases of {owner}/{slug}: {exc}")
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"  warning: could not read the releases of {owner}/{slug}: {exc}")

        if not releases:
            continue

        if isinstance(releases, list):
            tag = str((releases[0] or {}).get("tag_name") or "") if releases else ""
        else:
            tag = str((releases or {}).get("tag_name") or "")
        if tag:
            versions[slug] = tag

    return versions


def build_body(project: dict, summary: str, detail: str) -> str:
    """Build the Markdown body from the dataset fields."""
    lines: list[str] = []

    if detail:
        lines.append(detail.strip())
        lines.append("")

    features = project.get("features") or []
    if features:
        lines.append("## Features")
        lines.append("")
        for feature in features:
            lines.append(f"- {feature}")
        lines.append("")

    tech = project.get("tech") or []
    if tech:
        lines.append("## Stack")
        lines.append("")
        lines.append(", ".join(tech))
        lines.append("")

    if project.get("install"):
        lines.append("## Install")
        lines.append("")
        lines.append("```bash")
        lines.append(project["install"].strip())
        lines.append("```")
        lines.append("")

    meta: list[str] = []
    for label, key in (
        ("Language", "lang"),
        ("License", "license"),
        ("Status", "status"),
    ):
        if project.get(key):
            meta.append(f"**{label}:** {project[key]}")
    topics = project.get("topics") or []
    if topics:
        meta.append(f"**Topics:** {', '.join(topics)}")
    if meta:
        lines.append("## Details")
        lines.append("")
        lines.extend(meta)
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def merge_projects(dataset: list[dict], extras: list[dict]) -> list[dict]:
    """Return the dataset with the extra projects placed among it.

    An extra project names the slug it follows, so a repository that arrived
    after the dataset was taken sits where the dataset's own grouping puts
    it rather than at the end of the list.
    """
    ordered = list(dataset)

    for extra in extras:
        after = (extra.get("after") or "").strip()
        if not after:
            ordered.append(extra)
            continue

        index = next(
            (
                position + 1
                for position, project in enumerate(ordered)
                if project.get("slug") == after
            ),
            len(ordered),
        )
        ordered.insert(index, extra)

    return ordered


def main() -> int:
    projects = merge_projects(load_projects(), EXTRA_PROJECTS)
    print(f"loaded {len(projects)} projects from the dataset")

    print("reading the live repository facts from GitHub")
    facts = fetch_github_facts()
    print(f"  {len(facts)} repositories across {', '.join(ORGANISATIONS)}")

    print("reading the latest release of each project")
    versions = fetch_release_versions(projects, facts)
    print(f"  {len(versions)} projects have cut a release")

    from app import create_app
    from app.extensions import db
    from app.models import Project
    from app.services import projects as project_service

    app = create_app()

    created = 0
    updated = 0
    missing: list[str] = []
    corrected = 0

    with app.app_context():
        for index, project in enumerate(projects):
            title = project["name"]
            slug = project["slug"]

            summary = (project.get("summary") or project.get("tagline") or "").strip()
            detail = (project.get("detail") or "").strip()

            copy = PROSE.get(slug)
            if copy:
                summary = str(copy.get("summary", summary))
                detail = str(copy.get("detail", detail))
                for field in ("features", "install", "tech"):
                    if field in copy:
                        project[field] = copy[field]
                corrected += 1

            body = build_body(project, summary, detail)

            category = (project.get("category") or "").strip().lower()
            style = CATEGORY_STYLE.get(category, "minimal")
            if slug == "blog":
                style = "shell"

            features = []
            for feature in project.get("features") or []:
                features.append({"title": feature, "text": ""})

            fact = facts.get(slug.lower()) or facts.get(title.lower()) or {}
            if not fact:
                missing.append(f"{title} ({slug})")

            existing = Project.query.filter_by(slug=slug).first()
            if existing is None:
                existing = Project(slug=slug)
                db.session.add(existing)
                created += 1
            else:
                updated += 1

            existing.title = title
            existing.summary = summary[: project_service.MAX_SUMMARY_LENGTH]
            existing.body = body
            existing.published = True
            existing.sort_order = index
            existing.repo_url = fact.get("url") or project.get("url") or None
            existing.landing_style = style
            existing.show_in_nav = False
            existing.category = category
            existing.features = features

            status = STATUS_MAP.get((project.get("status") or "").strip().lower(), "beta")
            existing.status = status
            existing.version = versions.get(slug.lower(), "") or ""

            if fact:
                existing.github_owner = fact["owner"]
                existing.github_repository = title
                existing.github_stars = fact["stars"]
                existing.language = fact["language"]
                existing.license = fact["license"]
                existing.topics = fact["topics"]
                existing.archived = fact["archived"]

        db.session.commit()

        total = Project.query.count()
        stars = sum(p.github_stars or 0 for p in Project.query.all())
        languages = len({p.language for p in Project.query.all() if p.language})
        archived = Project.query.filter_by(archived=True).count()

        print(f"created {created}, updated {updated}, total projects in db: {total}")
        print(f"applied curated copy for {corrected} projects")
        print(f"facts: {stars} stars, {languages} languages, {archived} archived")
        if not facts:
            print("no repository facts were read: the stored facts are left alone")
            print("and no repository is reported missing. Re-run once the GitHub")
            print("API rate limit has reset.")
        elif missing:
            print("not found on GitHub: " + ", ".join(missing))

    return 0


if __name__ == "__main__":
    sys.exit(main())
