#!/usr/bin/env bash
# Record the full top-level help from this checkout for the CLI reference.
set -euo pipefail
cd "$(dirname "$0")"

# Normalize terminal width, color, and padding so the snapshot is reproducible.
help_text=$(COLUMNS=80 NO_COLOR=1 TERM=dumb uv run --locked mcph -h | sed 's/[[:blank:]]*$//')
printf '$ mcph -h\n%s\n' "$help_text" > cli-help.txt
