"""Centralized output rendering for human and JSON modes."""

from __future__ import annotations

import json
import sys
from typing import Any

import click

from devlog_cli.result import Result


def _resolve_quiet(explicit: bool | None) -> bool:
    """Resolve the quiet setting, falling back to the active CLI context."""
    if explicit is not None:
        return explicit
    context = click.get_current_context(silent=True)
    if context is None:
        return False
    return bool(getattr(context.obj, "quiet", False))


def render_human(
    result: Result, *, verbose: bool = False, file: Any = None, quiet: bool = False
) -> None:
    """Render a result for a human reader.

    Quiet suppresses the summary of a successful result. A failure is always
    reported, and JSON output is never suppressed.
    """
    out = file or sys.stderr
    if result.ok:
        if quiet:
            return
        print(result.summary, file=out)
    else:
        print(f"Error: {result.summary}", file=out)
    if verbose:
        for w in result.warnings:
            print(f"  Warning: {w}", file=out)
        for r in result.remediation:
            print(f"  Hint: {r}", file=out)
        if result.details:
            print(f"  Details: {json.dumps(result.details)}", file=out)


def render_json(result: Result, *, file: Any = None) -> None:
    out = file or sys.stdout
    print(result.to_json(indent=2), file=out)


def render(
    result: Result,
    *,
    json_mode: bool = False,
    verbose: bool = False,
    file: Any = None,
    quiet: bool | None = None,
) -> None:
    """Render a result in JSON or human form."""
    if json_mode:
        render_json(result, file=file or sys.stdout)
    else:
        render_human(result, verbose=verbose, file=file, quiet=_resolve_quiet(quiet))
