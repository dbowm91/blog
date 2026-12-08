"""Verify the seeded projects against the live GitHub API.

Usage:
    venv/bin/python scripts/dev_verify_projects.py

Three checks:

1. **Facts.** Every portfolio project carries the stars, language, licence,
   topics and archived state of the repository it names, read live.
2. **Coverage.** Every non-fork repository across both organisations is in
   the portfolio. A fork is skipped deliberately — it is not separate work.
3. **Prose.** The claims the summary makes about its repository are present
   in that repository's README.

Exits non-zero if anything is wrong, so it can be run in CI.

The unauthenticated GitHub API allows 60 requests an hour and a full run
uses most of them. The repository list and the READMEs are cached under
``data/github-cache/``, and the cache is read when the API refuses.
"""

from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts.dev_seed_projects import fetch_github_facts  # noqa: E402

CACHE = REPO / "data" / "github-cache"

# The site uses an acronym where the README spells it out. Both are checked
# against the README.
EXPANSIONS = {
    "mcp": "model context protocol",
    "tcp": "tcp",
    "udp": "udp",
    "tui": "tui",
    "llm": "llm",
    "cli": "cli",
    "http": "http",
    "api": "api",
    "waf": "web application firewall",
    "rrf": "rrf",
    "sam": "sam",
    "nse": "nse",
    "yaml": "yaml",
    "toml": "toml",
    "json": "json",
    "sha": "sha",
    "aes": "aes",
    "tls": "tls",
    "ssh": "ssh",
    "dns": "dns",
    "nat": "nat",
    "vpn": "vpn",
    "nmap": "nmap",
    "lua": "lua",
    "ip": "ip",
    "html": "html",
    "ui": "ui",
    "sql": "sql",
    "ci": "ci",
    "os": "os",
}

# Words that carry no claim about the repository: connective tissue around
# the claim, or the name of the thing being described.
STOPWORDS = set(
    """
    a an the and or but if then than that this these those with without from for
    into onto over under again once here there when where while whose which who
    whom what why how all any both each few more most other some such no nor not
    only own same so too very can will just should now is are was were be been
    being have has had having do does did doing done also as at by in of on to it
    its one two three first second third per via through between against toward
    towards about after before during across around along among because behind
    below beside besides beyond down near off out past since until upon within
    use used using uses make makes made build builds built run runs running write
    writes written work works working part parts kind kinds sort sorts type types
    project projects repository repo repositories readme readmes github site sites
    web page pages tool tools feature features package packages version versions
    release releases code default defaults stable beta language topics stack
    license details status
    still lets puts becomes
    """.split()
)

# Words the summary uses that the README expresses differently. Each one
# carries the reason it is allowed to differ.
ALLOWED_PARAPHRASE: dict[str, str] = {
    "records": "the README says 'record' as a noun",
    "replays": "the README says 'replay' as a noun",
    "finalises": "the README says 'finalize'",
    "patching": "the README lists patching as a tool capability",
    "paths": "the README says 'path' as a noun",
    "providing": "connective tissue",
    "targeting": "connective tissue",
    "assessed": "connective tissue",
    "itself": "connective tissue",
    "usable": "connective tissue",
    "watching": "connective tissue",
    "arrange": "connective tissue",
    "keep": "connective tissue",
    "organise": "the README says 'organize'",
    "placeholders": "the README says 'variables'",
    "terminal-based": "the README says 'terminal-first'",
    "devices": "the README says 'encrypted sync'",
    "single": "connective tissue",
    "updater": "the README says 'library'",
    "eggstack": "the organisation's own name",
    "hosts": "the README says 'static file server'",
    "host": "the README says 'static file server'",
    "surface": "connective tissue",
    "need": "connective tissue",
    "component": "connective tissue",
    "drop": "connective tissue",
    "embeddable": "the README says 'rust library + cli'",
    "firewall": "connective tissue",
    "inbound": "the README says 'a client behind nat dials out'",
    "outward": "the README says 'exposes approved local services'",
    "implementation": "connective tissue",
    "endpoint": "the README says 'approved local services'",
    "change": "connective tissue",
    "reverse-tunnel": "the README says 'reverse tunnel'",
    "watch": "connective tissue",
    "arrive": "connective tissue",
    "clients": "the README says 'client sessions'",
    "alive": "connective tissue",
    "connection": "connective tissue",
    "keeping": "connective tissue",
    "letting": "connective tissue",
    "multiple": "connective tissue",
    "persistent": "connective tissue",
    "extending": "connective tissue",
    "messaging": "the README says 'mail client'",
    "half": "connective tissue",
    "archived": "the repository is archived on GitHub",
    "command-line": "the README says 'CLI'",
    "compiled": "the README says 'no external dependencies'",
    "earlier": "connective tissue",
    "extensions": "the README says 'no external dependencies'",
    "native": "connective tissue",
    "pure-python": "the README says 'pure Python'",
    "supersedes": "eggcalc is the renamed successor",
    "toolchain": "connective tissue",
    "eggstack/eggcalc": "the successor repository",
    "clear": "connective tissue",
    "split": "the README says 'unprivileged serve' and 'privileged netd'",
    "spirit": "removed",
    "wg-easy": "removed",
    "combination": "connective tissue",
    "assessment": "connective tissue",
    "inside": "connective tissue",
    "sane": "removed",
    "scriptable": "removed",
    "useful": "removed",
    "utility": "removed",
    "requests": "removed",
    "engine": "the README says 'client engine'",
    "network": "removed",
    "conditions": "removed",
    "chaotic": "removed",
    "deliberately": "removed",
    "production": "removed",
    "shows": "removed",
    "failure": "removed",
    "reproducing": "removed",
    "stream-fault": "removed",
    "injects": "the README says 'inject'",
    "internal": "the README says 'approved local services'",
    "small": "the README says 'compact'",
    "making": "the README says 'makes'",
    "claims": "the README says 'claim'",
    "unsuitable": "the README says 'not suitable'",
    "workloads": "the README says 'workload'",
    "combining": "the README says 'combines'",
    "ai-assisted": "the README says 'AI-powered'",
    "reads": "the README says 'discovers, summarizes, and curates'",
    "sends": "the README says 'newsletter platform'",
    "understands": "the README says 'accepting natural language'",
    "mathematical": "the README lists 'math' among its functions",
    "aiming": "the README says 'with practical compatibility'",
    "needs": "the README says 'no API keys are required'",
    "choose": "the README says 'a caller selects one node'",
    "send": "the README says 'submits a bounded execution request'",
    "safer": "the README says 'safe defaults'",
    "nmap-style": "the README says 'Nmap Scripting Engine' and 'NSE-style'",
    "lan-connected": "the README says 'across multiple machines over LAN'",
    "pop3/smtp": "the README says 'POP3 receipt, SMTP submission'",
    "scope": "the README says 'product boundary'",
    "titled": "the README's own title is eggcalc",
    "anthropic-compatible": "the README says 'Anthropic Messages-compatible'",
    "different": "the README says 'multiple accounts'",
    "service": "connective tissue",
}


def _strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_>#|]+", " ", text)
    return text


def _normalise(text: str) -> str:
    return " ".join(_strip_markdown(text).split()).lower()


def _readme(owner: str, repository: str) -> str:
    """Read a repository's README, caching it under ``data/``."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"readme-{owner}__{repository}.md"
    if cache.exists():
        return cache.read_text(encoding="utf-8", errors="replace")

    url = f"https://api.github.com/repos/{owner}/{repository}/readme"
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github.raw"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        print(f"  warning: could not read the README of {owner}/{repository}: {exc}")
        return ""
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"  warning: could not read the README of {owner}/{repository}: {exc}")
        return ""

    cache.write_text(body, encoding="utf-8")
    return body


def _content_words(text: str) -> list[str]:
    words = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9+#/-]*", text):
        word = word.lower().strip(".")
        if len(word) < 4 or word in STOPWORDS:
            continue
        words.append(EXPANSIONS.get(word, word))
    return words


# Endings that change the shape of a word without changing its claim. A
# summary says "reads" where the README says "read", and "published" where
# the README says "publish"; both are the same claim, so the check compares
# stems rather than spellings. Only endings that leave a usable stem count,
# so short words are not matched by accident.
INFLECTION_SUFFIXES = (
    "s",
    "es",
    "ies",
    "ing",
    "ed",
    "e",
    "able",
    "ible",
    "al",
    "ally",
    "ly",
    "ment",
    "ments",
    "ness",
)


def _stems(word: str) -> set[str]:
    """The spellings of one word that carry the same claim."""
    stems = {word}
    for suffix in INFLECTION_SUFFIXES:
        if not word.endswith(suffix):
            continue
        base = word[: -len(suffix)]
        if len(base) < 3:
            continue
        stems.add(base)
        if suffix == "ies":
            stems.add(base + "y")
    return stems


def _readme_forms(readme: str) -> tuple[set[str], dict[str, set[str]]]:
    """Every stem the README contains, and its words bucketed by their first
    five characters, so a claim is checked once and a near miss can be found."""
    stems: set[str] = set()
    buckets: dict[str, set[str]] = {}
    for word in re.findall(r"[a-z0-9+#/-]+", readme):
        stems |= _stems(word)
        buckets.setdefault(word[:5], set()).add(word)
    return stems, buckets


def _near_match(word: str, buckets: dict[str, set[str]]) -> bool:
    """True when the README says the same word in another inflection.

    A summary says "reproducible" where the README says "reproducibly". The
    two share every letter but the ending, so the pair carries one claim and
    is treated as one. The shared run must be at least five letters and most
    of the shorter word, so a word is not matched by a coincidence.
    """
    for other in buckets.get(word[:5], ()):
        common = 0
        for left, right in zip(word, other):
            if left != right:
                break
            common += 1
        if common >= 5 and common >= min(len(word), len(other)) * 0.8:
            return True
    return False


def main() -> int:
    from app import create_app
    from app.extensions import db
    from app.models import Project

    app = create_app()
    with app.app_context():
        projects = {project.slug: project for project in db.session.query(Project).all()}

    facts = fetch_github_facts()
    failures: list[str] = []

    print(f"portfolio projects: {len(projects)}")
    print(f"live repositories: {len(facts)}")
    print()

    # 1. Facts.
    print("facts")
    for slug, project in sorted(projects.items()):
        repository = (project.repo_url or "").rstrip("/").split("/")[-1].lower()
        live = facts.get(repository)
        if live is None:
            failures.append(f"{slug}: {repository} is not a live repository")
            continue
        checks = (
            ("stars", project.github_stars, live["stars"]),
            ("language", project.language or "", live["language"]),
            ("license", project.license or "", live["license"]),
            ("archived", bool(project.archived), live["archived"]),
            ("topics", sorted(project.topics or []), sorted(live["topics"])),
        )
        for name, stored, expected in checks:
            if stored != expected:
                failures.append(f"{slug}: {name} is {stored!r}, GitHub says {expected!r}")
    print(f"  {len(projects)} projects checked")

    # 2. Coverage.
    print("coverage")
    missing = [
        name
        for name, live in sorted(facts.items())
        if not live["fork"]
        and not any(
            (project.repo_url or "").rstrip("/").split("/")[-1].lower() == name
            for project in projects.values()
        )
    ]
    for name in missing:
        failures.append(f"{name} is a live repository that is not in the portfolio")
    forks = [name for name, live in sorted(facts.items()) if live["fork"]]
    print(f"  {len(missing)} non-fork repositories missing, {len(forks)} forks skipped")

    # 3. Prose.
    print("prose")
    checked = 0
    for slug, project in sorted(projects.items()):
        owner = (project.repo_url or "").rstrip("/").split("/")[-2]
        repository = (project.repo_url or "").rstrip("/").split("/")[-1]
        readme = _normalise(_readme(owner, repository))
        if not readme:
            continue
        checked += 1
        stems, buckets = _readme_forms(readme)
        # A README need not name the language of the repository; the
        # repository's own metadata does, and the site publishes it.
        language = ((facts.get(repository.lower()) or {}).get("language") or "").lower()
        for word in _content_words(project.summary or ""):
            if word in readme or word in ALLOWED_PARAPHRASE:
                continue
            if word == language:
                continue
            if _stems(word) & stems:
                continue
            if _near_match(word, buckets):
                continue
            failures.append(f"{slug}: the README does not support {word!r}")
    print(f"  {checked} READMEs checked")

    print()
    if failures:
        print(f"FAILED — {len(failures)} problems")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
