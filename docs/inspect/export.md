# Schema Export & Snapshots

`mcph server inspect` can export raw tool parameter JSON Schemas, machine-readable snapshot artifacts, and compare snapshots offline with `mcph server diff`.

This page uses [`examples/inspector`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/inspector). **Every output on this page is a file of that folder**, recorded from a real run by `record.sh`.

---

## Exporting tool input schemas (`--schema`)

To extract raw tool JSON Schemas for documentation, validation, or piping to `jq`:

```bash
mcph server inspect orders --schema | jq .
```

```json
--8<-- "examples/inspector/outputs/3-inspect-schema.json"
```

---

## Exporting full inspection metadata (`--json`)

To export complete server metadata, protocol identity, token statistics, and full schemas:

```bash
mcph server inspect orders --json
```

```json
--8<-- "examples/inspector/outputs/4-inspect-snapshot-v1.json"
```

The exported snapshot follows the versioned schema [`inspect-snapshot.schema.json`](https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-snapshot.schema.json).

---

## Comparing server snapshots (`mcph server diff`)

To track how server definitions, schemas, and token weights change across versions or git branches, compare two exported JSON snapshots:

```bash
# Export snapshots at two points in time
mcph server inspect orders --json > base.json
# ... make schema/tool changes ...
mcph -c mcph-v2.yaml server inspect orders --json > head.json

# Compare snapshots offline and fail on tool definition changes
mcph server diff base.json head.json --strict
```

`--strict` is useful in CI: it prints the same diff but exits with status `1` if any tool was added, removed, or changed. It also works with `--json`. Omit `--strict` to report changes without failing.

```console
--8<-- "examples/inspector/outputs/6-server-diff.txt"
```

### Machine-readable diff export (`--json`)

Pass `--json` to export the diff report as structured JSON for CI gates, pull request bots, or automated regression checks:

```bash
mcph server diff base.json head.json --json | jq .
```

```json
--8<-- "examples/inspector/outputs/7-server-diff.json"
```

The exported diff follows the versioned schema [`inspect-diff.schema.json`](https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-diff.schema.json).

### Diff contract & behavior

- **Tool matching:** Tools are matched by their client-visible name.
- **Schema normalization:** JSON Schema dictionary keys are normalized recursively, preventing false diffs caused solely by key reordering.
- **Detailed changes:** Diffs highlight description/title updates, added/removed/modified parameters, required property changes, output schema additions/removals, and behavioral annotation hints (`[read-only]`, `[destructive]`, `[idempotent]`, `[open-world]`).
- **Token deltas:** Measures per-tool and total server estimated definition-token weight deltas.
- **Exit codes:** `0` for a successful comparison, `1` if `--strict` is set and there are tool definition changes, and `2` if a snapshot is missing, unreadable, or invalid. Changes to server metadata or token estimates alone do not fail strict mode.

---

## Next

- [Inspector](inspector.md): Interactive schema inspection and tool parameter details.
- [Profiler](profiler.md): Analyze token weight rankings, schema bloat, and context budgeting.
- [Diagnostic Checks](../doctor/checks.md): Run automated pre-flight checks and lint rules.
