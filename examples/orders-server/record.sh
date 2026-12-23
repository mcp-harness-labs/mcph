#!/usr/bin/env bash
# Records the outputs that the pages "Overview", "Configuration & Auth", "Diagnostic Checks", "Rules" and the
# CLI reference show for this server, into outputs/.
#
# Nothing here calls a model. `mcph doctor run` starts the server, which is `python server.py`. Run it
# from this folder, with `mcph` and `mcp>=2` installed and `python` on the PATH.
set -u
cd "$(dirname "$0")"
mkdir -p outputs

# record FILE COMMAND...: writes "$ COMMAND" and what it printed (standard output and error) to outputs/FILE.
# The folder of the repository is written as /path/to, so that the outputs are the same on every machine.
record() {
    local file="$1"; shift
    local shown="" arg
    for arg in "$@"; do
        case "$arg" in
            *" "*|*"?"*) shown="$shown \"$arg\"" ;;
            *) shown="$shown $arg" ;;
        esac
    done
    { echo "\$$shown"; "$@" 2>&1; } | sed "s|$(cd ../.. && pwd)|/path/to|g" > "outputs/$file"
}

# The outputs of `mcph init` are made in an empty folder, which is written as /path/to too.
init() {
    local file="$1"; shift
    local folder; folder=$(cd "$(mktemp -d)" && pwd -P)
    { echo "\$ mcph init --server-cmd \"$2\""; (cd "$folder" && mcph init "$@" 2>&1); } | sed "s|$folder|/path/to|g" > "outputs/$file"
    rm -r "$folder"
}

record_doctor_diff() {
    local base=outputs/14-doctor-base.json head=outputs/15-doctor-head.json status=0
    mcph doctor run --json > "$base" || return
    mcph -c rules.yaml doctor run --json > "$head" || status=$?
    if [[ "$status" != 1 ]]; then
        printf 'Expected Doctor to exit with 1 for rules.yaml; got %s\n' "$status" >&2
        return 1
    fi
    {
        printf '$ mcph doctor diff %s %s\n' "$base" "$head"
        mcph doctor diff "$base" "$head"
    } > outputs/16-doctor-diff.txt
}

record_redacted_exports() {
    # A public fixture key for this example only. Never reuse it for a real project.
    local -x MCPH_REDACTION_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
    mcph server inspect orders --json --redact > outputs/17-inspect-telemetry.json &&
        mcph doctor run --json --redact > outputs/18-doctor-telemetry.json
}

case "${1:-}" in
    --doctor-diff-only) record_doctor_diff; exit $? ;;
    --redacted-only) record_redacted_exports; exit $? ;;
esac

init 1-init-node.txt --server-cmd "node dist/server.js"
init 2-init-python.txt --server-cmd "python src/server.py"

record 3-doctor-run.txt mcph doctor run
record 4-doctor-run-strict.txt mcph -c strict.yaml doctor run
record 5-doctor-run-timeout.txt mcph doctor run --timeout 0.1
record 6-doctor-rules.txt mcph doctor rules
record 7-doctor-rules-set.txt mcph -c rules.yaml doctor rules
record 8-doctor-run-rules.txt mcph -c rules.yaml doctor run
record 9-pack-list.txt mcph pack list
record 10-config-typo.txt mcph -c invalid-typo.yaml doctor run
record 11-config-many.txt mcph -c invalid-many.yaml doctor run
record 12-config-unknown-rule.txt mcph -c invalid-unknown-rule.yaml doctor run
record 13-config-bad-severity.txt mcph -c invalid-severity.yaml doctor run
record_doctor_diff && record_redacted_exports
