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

``CORRECTIONS`` holds the prose that was wrong when it was first written,
now checked against the repository README and corrected. Every entry there
is a claim the README does not support, or does not support in the form it
was written.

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

# Prose that was checked against the repository README and corrected.
#
# Each entry says what was wrong and why, so the correction can be
# re-checked later against a README that has itself changed.
CORRECTIONS: dict[str, dict[str, str]] = {
    "eggpack": {
        "summary": (
            "Producer-side release construction for Eggstack: turns a versioned "
            "release contract into a build/qualify/finalize plan, a deterministic "
            "GitHub Actions workflow, and a draft-only GitHub release."
        ),
        "detail": (
            "Eggpack never publishes — the release it builds is a draft — and it "
            "does not replace Eggup, which remains the consumer-side verified "
            "install, update and rollback layer. The split is deliberate: one "
            "project constructs the release, the other makes installing it safe."
        ),
        "why": (
            "The old text described eggpack as the shared packaging machinery "
            "behind checksum-verified installers. That is Eggup's job; the "
            "README is explicit that eggpack does not replace it, and the word "
            "'installer' does not appear in the README at all."
        ),
    },
    "i2pr-sam": {
        "summary": (
            "A clean-room Rust SAM client and tunnel-management toolkit for I2P — "
            "the client half of the SAM v3 protocol, deliberately separate from "
            "the i2pr router."
        ),
        "detail": (
            "The split is deliberate: i2pr owns the SAM *server* adapter over "
            "its own router services, while i2pr-sam owns the reusable SAM "
            "*client* side — wire protocol, state, sessions and router "
            "interoperability. Keeping them apart means the client can be used "
            "against any router, not only the one in the same workspace."
        ),
        "why": (
            "The old text called this a 'SAM bridge for i2pr'. The README "
            "says the project is intentionally separate from the i2pr router "
            "and owns the client side."
        ),
    },
    "i2pr-mail": {
        "summary": (
            "A backend-first Rust mail client for I2P in-network mail services, "
            "designed as a managed native application for i2pr."
        ),
        "detail": (
            "The product boundary is narrow on purpose: Postman-compatible POP3 "
            "receipt, SMTP submission, durable local mail state, MIME parsing "
            "and building, and a frontend-neutral application API. Direct "
            "clearnet delivery is not supported — the client talks to in-network "
            "services only."
        ),
        "why": (
            "The old text ended with 'send and receive messages privately "
            "inside I2P'. The i2pr family states plainly that it makes no "
            "anonymity or privacy claim, so the word 'privately' contradicted "
            "the project's own stated stance. The old summary also called it "
            "'a usable messaging client', but the README is backend-first "
            "and puts the graphical frontend out of scope."
        ),
    },
    "i2pr-irc": {
        "detail": (
            "The product boundary is deliberately narrow: upstream IRC traffic "
            "is I2P-only. There is no clearnet IRC connector, no system-DNS "
            "fallback, no generic proxying, no DCC and no HTTP side channel — "
            "the bouncer's whole job is to keep one persistent, I2P-only IRC "
            "connection alive so reconnects do not cost you your session."
        ),
        "why": (
            "The old text described a bouncer generically. The README is "
            "specific about what it will not do, and that list is the most "
            "useful thing about it."
        ),
    },
    "i2pr-tc": {
        "summary": (
            "A Rust BitTorrent client purpose-built for the I2P network, "
            "intended to run as a managed native application alongside i2pr."
        ),
        "why": (
            "The old text said 'built on top of the i2pr I2P router'. The "
            "README says the client runs *alongside* i2pr, not on top of it."
        ),
    },
    "snip-it": {
        "summary": (
            "A fast, terminal-based snippet manager: fuzzy search your command "
            "library, expand <variable> placeholders on the fly, organise "
            "snippets into libraries, and keep devices in sync through an "
            "optional self-hosted server."
        ),
        "detail": (
            "snip-it (`snp`) stores commands as plain TOML you can read and edit "
            "without the tool, then finds them with fuzzy search and fills in "
            "variables at the moment you use them. The TUI is keyboard-driven "
            "throughout. Sync is optional and self-hosted: snippet content is "
            "encrypted with AES-256-GCM before it leaves the machine and the "
            "server stores only ciphertext, while sync metadata — snippet IDs, "
            "timestamps, device ID and deletion markers — travels in the clear. "
            "The README is blunt about the boundary: commands chosen with `snp "
            "run` are executed through your shell exactly as stored after "
            "expansion — it is a snippet manager, not a sandbox."
        ),
        "why": (
            "The old text promised 'end-to-end encryption'. The README says "
            "the sync is self-hosted and encrypts content with AES-256-GCM, "
            "and it is explicit that the sync metadata travels in the clear."
        ),
    },
    "nl-clicalc": {
        "summary": (
            "A pure-Python command-line calculator with unit conversion — no "
            "compiled extensions, no native toolchain. Archived: this is the "
            "earlier version of eggstack/eggcalc, which supersedes it."
        ),
        "detail": (
            "Pure Python, single-purpose, and easy to read. It is archived: "
            "eggstack/eggcalc is the same idea carried forward, with the same "
            "natural-language and unit-conversion surface, and is where new work "
            "happens."
        ),
        "why": (
            "The old text described it as 'Stable' and said nothing about its "
            "state. The repository is archived on GitHub, and its README is "
            "titled eggcalc — it is the predecessor of eggstack/eggcalc."
        ),
    },
    "cargo-cleanme": {
        "summary": (
            "Finds reclaimable Cargo build artifacts and cleans them through "
            "Cargo — never by deleting directories behind Cargo's back."
        ),
        "detail": (
            "The rule is that nothing is deleted by hand: every removal is "
            "delegated to Cargo and gated on a fresh, complete ownership proof, "
            "so a directory Cargo still owns is never touched. `--dry-run` runs "
            "the whole decision path and removes nothing, and scanning is a "
            "separate step from cleaning."
        ),
        "why": (
            "The old text framed it as recovering what `cargo clean` leaves "
            "behind. The README's actual guarantee is stronger and more "
            "interesting: it cleans *through* Cargo and never deletes "
            "directories."
        ),
    },
    "eggprobe": {
        "summary": (
            "JSON-first network diagnostics: a typed plan and report contract, "
            "with the binary as a thin adapter that owns no networking itself."
        ),
        "detail": (
            "eggprobe-core owns the plan and report contract and does all the "
            "probing — direct DNS, TCP and TLS, Eggfetch-backed HTTP/1.1 and "
            "HTTP/2, Eggress-routed TCP, TLS and HTTP, and typed assertions. The "
            "eggprobe binary is a thin presentation adapter on top of it and "
            "owns no networking, which is what makes the output worth piping "
            "into something else."
        ),
        "why": (
            "The old text was a generic description of a diagnostics tool. The "
            "README's distinctive claims are JSON-first output and the "
            "separation between the core and the binary."
        ),
    },
    "eggwork": {
        "summary": (
            "A Rust-native, fixed-target remote execution fabric: select one "
            "node, submit a bounded request, and watch machine-readable "
            "lifecycle events arrive."
        ),
        "detail": (
            "It is deliberately not another scheduler — there are no global "
            "queues, no worker selection and no fairness policy. A caller names "
            "the node it wants, submits a bounded execution request, and "
            "receives terminal state plus the artifacts it declared. One "
            "target, one request, one outcome."
        ),
        "why": (
            "The old text called it the 'execution layer that lets the "
            "toolchain scale work across machines'. The README is explicit "
            "that it is not a scheduler and that it is fixed-target."
        ),
    },
    "eggplan": {
        "summary": (
            "A repository-local planning and evidence mechanism: bounded plans, "
            "derived dependency readiness, observations through provider "
            "adapters, and closure assessed from structured state."
        ),
        "detail": (
            "The scope is deliberately narrow. Eggplan does not schedule or "
            "execute work, does not run your tests, and does not store model "
            "reasoning — it models bounded plans, derives which dependencies "
            "are ready, records what was observed through provider adapters, "
            "and assesses whether a plan has closed from that structured state."
        ),
        "why": (
            "The old text described a work-order engine that turns repository "
            "state into ordered items. The README describes a planning *and "
            "evidence* mechanism, and its list of non-goals is the clearer "
            "statement of what it is."
        ),
    },
    "eggbench": {
        "summary": (
            "A local-first experiment and evidence system: a versioned plan "
            "resolves against typed driver capabilities, runs managed workloads "
            "through explicit trial lifecycles, and finalises an immutable "
            ".eggb bundle."
        ),
        "detail": (
            "A measurement without a control is an anecdote, so the control is "
            "part of the artefact rather than a separate run. You describe the "
            "experiment as a versioned plan, Eggbench resolves it against what "
            "the drivers actually support, runs the trials through explicit "
            "lifecycles, and writes an immutable .eggb bundle. Comparison is a "
            "separate, offline, deterministic step over two finished bundles."
        ),
        "why": (
            "The old text described the harness in the abstract. The README's "
            "specific chain — plan, drivers, trials, .eggb bundle, offline "
            "comparison — is what makes it reproducible."
        ),
    },
    "eggreplay": {
        "summary": (
            "Records real HTTP interactions once and replays them offline — "
            "deterministically, in CI, with no origin running and no network "
            "flakiness."
        ),
        "detail": (
            "The replay is semantic rather than byte-for-byte: flows, matching, "
            "scenarios, redaction and comparison are all part of the model, so a "
            "captured session still means something after the internals "
            "underneath it have moved on. The same fixture can be pointed at a "
            "live service to diff a candidate against a recorded baseline."
        ),
        "why": (
            "The old text spoke of 'bytes on the wire' and 'raw packet "
            "replay'. EggReplay records HTTP interactions and owns HTTP "
            "semantics; it is not a packet recorder."
        ),
    },
    "eggup": {
        "summary": (
            "The updater library behind eggstack releases: safe, verified local "
            "updates of one or more application artifacts."
        ),
        "detail": (
            "Updating a CLI in place is subtler than it sounds — the file being "
            "replaced may be the file you are running from. Eggup owns "
            "staging, SHA-256 integrity verification, bounded candidate "
            "validation, destination-ownership revalidation, locking, "
            "replacement, rollback and recovery evidence, so each eggstack "
            "project does not re-implement it."
        ),
        "why": (
            "The old text mentioned version discovery and checksum "
            "verification but left out rollback, locking and recovery "
            "evidence, which are most of what the library does."
        ),
    },
    "eggsec-nse": {
        "detail": (
            "Running Nmap-style scripts from a dedicated Rust-hosted runtime "
            "keeps script execution away from the assessment engine itself, and "
            "the runtime is usable on its own rather than only as part of a "
            "full scan. The scope is stated plainly: it targets practical "
            "compatibility for supported script categories, and does not claim "
            "full Nmap NSE compatibility."
        ),
        "why": (
            "The old text stated the sandboxing without the scope caveat the "
            "README is careful to include."
        ),
    },
    "optimizations": {
        "detail": (
            "Micro-optimizations that are measured rather than assumed — the "
            "repository carries the benchmark harness beside the changes, so "
            "the numbers are as much the point as the code."
        ),
        "why": (
            "The old text claimed each change is paired with evidence. The "
            "repository does carry benching.py, so the claim holds, but it was "
            "worth making the evidence concrete."
        ),
    },
    "eggserve": {
        "summary": (
            "A hardened, HTTP-correct static file server and a reusable "
            "static-serving library for Python and Rust — a safe alternative to "
            "`python -m http.server`, with the same mental model."
        ),
        "why": (
            "The old text called it 'a simple, small HTTP server — the minimal "
            "surface you need for a local service, a health endpoint, or a "
            "static file host'. The README describes a hardened static file "
            "server and a reusable library, and the words 'health' and "
            "'endpoint' do not appear in it at all."
        ),
    },
    "eggchaos": {
        "summary": (
            "A deterministic chaos proxy for TCP streams and UDP datagrams — "
            "injects latency, bandwidth limits, blackholes, byte limits, slow "
            "closes, slicing, disconnects and stream loss reproducibly, from "
            "versioned seeds."
        ),
        "why": (
            "The old text called it 'a stream-fault engine for deliberately "
            "reproducing chaotic network conditions'. The README is precise "
            "about the layer it works at — TCP streams and UDP datagrams — and "
            "says outright that it is not an IP-layer impairment tool, so "
            "'network conditions' claimed more than the project does."
        ),
    },
    "wg-basic": {
        "summary": (
            "A Linux-native WireGuard appliance in one small Rust binary — "
            "unprivileged `serve` owns the SQLite desired state and the "
            "management HTTP surface, privileged `netd` applies it to the kernel."
        ),
        "why": (
            "The old text said the design was 'in the spirit of wg-easy' and "
            "called the two halves daemons. Nothing in the README mentions "
            "wg-easy, and it names the two processes: `serve` and `netd`."
        ),
    },
    "synvoid": {
        "summary": (
            "A multi-process web application firewall and reverse proxy written "
            "in Rust — combining streaming inspection, rate limiting, bot "
            "controls, an operator admin API and UI, and feature-gated DNS and "
            "mesh services in one Rust workspace."
        ),
        "why": (
            "The old text called SynVoid 'a distributed web application "
            "firewall'. The README says 'multi-process' — a different claim, "
            "and the narrower one: nothing says the processes are spread "
            "across machines."
        ),
    },
    "eggfetch": {
        "summary": (
            "A Rust-native async HTTP client engine (Tokio + Hyper) with Python "
            "bindings and a CLI — HTTP/1.1, HTTP/2 and experimental HTTP/3, with "
            "streaming bodies and connection pooling."
        ),
        "why": (
            "The old text called it 'an HTTP requests utility — a scriptable "
            "client with sane defaults, used by other eggstack tools and "
            "useful on its own'. The README names it a client engine, and "
            "mentions neither safe defaults nor use by other tools."
        ),
    },
}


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

            fix = CORRECTIONS.get(slug)
            if fix:
                summary = fix.get("summary", summary)
                detail = fix.get("detail", detail)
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
        print(f"applied {corrected} prose corrections")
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
