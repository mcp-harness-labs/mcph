#!/usr/bin/env bash
# Records the outputs of Inspector, Server Diff, and direct tool examples into outputs/.
#
# Nothing here calls a model. Run it from this folder, with `mcph` and `mcp>=2`
# installed and `python` on the PATH.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p outputs

record() {
    local file="$1" expected_status="$2"; shift 2
    local shown="" arg status=0
    for arg in "$@"; do
        case "$arg" in
            *" "*|*"?"*) shown="$shown \"$arg\"" ;;
            *) shown="$shown $arg" ;;
        esac
    done
    {
        printf '$%s\n' "$shown"
        "$@" 2>&1 || status=$?
        if [[ "$status" != "$expected_status" ]]; then
            printf '%s: expected exit status %s, got %s\n' "$file" "$expected_status" "$status" >&2
            return 1
        fi
        if [[ "$status" != 0 ]]; then
            printf '\nExit status: %s\n' "$status"
        fi
    } | sed "s|$(cd ../.. && pwd)|/path/to|g" > "outputs/$file"
}

record_raw() {
    local file="$1"; shift
    "$@" 2>&1 | sed "s|$(cd ../.. && pwd)|/path/to|g" > "outputs/$file"
}

record 1-inspect.txt 0 mcph server inspect orders
record 2-inspect-profile.txt 0 mcph server inspect orders --profile
record_raw 3-inspect-schema.json mcph server inspect orders --schema
record_raw 4-inspect-snapshot-v1.json mcph server inspect orders --json
record_raw 5-inspect-snapshot-v2.json mcph -c mcph-v2.yaml server inspect orders --json
record 6-server-diff.txt 1 mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --strict
record_raw 7-server-diff.json mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --json
record 8-example-check.txt 0 mcph server example check orders

capture_dir=$(mktemp -d)
trap 'rm -rf "$capture_dir"' EXIT
mcph server example capture orders --output-dir "$capture_dir" >/dev/null
cp "$capture_dir/get-shipped-order.json" outputs/9-example-capture.json
