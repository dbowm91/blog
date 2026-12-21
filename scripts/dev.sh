#!/usr/bin/env bash
# Compatibility wrapper for scripts/setup-dev.sh.
echo "NOTE: dev.sh is now scripts/setup-dev.sh" >&2
echo "      Running scripts/setup-dev.sh --dev instead." >&2
echo "" >&2
exec "$(dirname "${BASH_SOURCE[0]}")/setup-dev.sh" --dev "$@"
