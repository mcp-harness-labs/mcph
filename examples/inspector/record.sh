#!/usr/bin/env bash
# Records the outputs of Inspector, Server Diff, and direct tool examples into outputs/.
#
# Nothing here calls a model. Run it from this folder, with `mcph` and `mcp>=2`
# installed and `python` on the PATH.
set -euo pipefail
cd "$(dirname "$0")"
example_dir=$PWD
repo_root=$(cd ../.. && pwd)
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
    } | sed "s|$repo_root|/path/to|g" > "$example_dir/outputs/$file"
}

record_raw() {
    local file="$1"; shift
    "$@" 2>&1 | sed "s|$repo_root|/path/to|g" > "$example_dir/outputs/$file"
}

if [[ ${1:-} != --direct-only ]]; then
    record_raw 1-inspect.md mcph server inspect orders
    record 2-inspect-profile.txt 0 mcph server inspect orders --profile
    record_raw 3-inspect-schema.json mcph server inspect orders --schema
    record_raw 4-inspect-snapshot-v1.json mcph server inspect orders --json
    record_raw 5-inspect-snapshot-v2.json mcph -c mcph-v2.yaml server inspect orders --json
    record 6-server-diff.txt 1 mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --strict
    record_raw 7-server-diff.json mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --json
    record 8-example-check.txt 0 mcph server example check orders
    record 12-inspect-metrics.txt 0 mcph server inspect orders --metrics --profile
fi

scratch=$(mktemp -d)
server_pid=''
cleanup() {
    if [[ -n $server_pid ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    fi
    rm -rf "$scratch"
}
trap cleanup EXIT
if [[ ${1:-} != --direct-only ]]; then
    mcph server example capture orders --output-dir "$scratch/named" >/dev/null
    cp "$scratch/named/get-shipped-order.json" outputs/9-example-capture.json
fi

python server.py --http >"$scratch/http.log" 2>&1 &
server_pid=$!
for _ in {1..100}; do
    if grep -q 'Uvicorn running on' "$scratch/http.log"; then break; fi
    if ! kill -0 "$server_pid" 2>/dev/null; then break; fi
    sleep 0.1
done
if ! grep -q 'Uvicorn running on' "$scratch/http.log"; then
    printf 'The example server did not start on port 8090.\n' >&2
    exit 1
fi

cp tool-examples.yaml "$scratch/"
cd "$scratch"  # No mcph.yaml here.
url=http://127.0.0.1:8090/mcp
record 10-url-profile.txt 0 mcph server inspect "$url" --profile --examples-file tool-examples.yaml
record 11-url-check.txt 0 mcph server example check "$url" --file tool-examples.yaml
