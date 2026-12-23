# Schema Export & Snapshots

`mcph server inspect` can export raw tool parameter JSON Schemas, machine-readable snapshots, and token metrics. Use `mcph server diff` to compare JSON snapshots offline.

The examples on this page use [`examples/inspector`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/inspector) and [`examples/orders-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server). Their `record.sh` scripts capture the outputs from real runs.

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

## Sharing redacted JSON

Use the redacted telemetry format when you want to share token estimates and detect changes without sending names, descriptions, or raw schemas. Set `MCPH_REDACTION_KEY` to a randomly generated 32-byte key encoded as 64 hex characters (`openssl rand -hex 32` generates one). Keep one key per project in your secret store, reuse it across comparable runs, and make it available only to trusted jobs. Don't give it to jobs that run untrusted PR code, MCP servers, or packs. The CLI consumes it from the environment before launching a server. A missing or invalid key produces no JSON.

```bash
mcph server inspect orders --json --redact > inspect.json
```

The [inspect telemetry schema](../schemas/inspect-telemetry.schema.json) retains opaque target and tool IDs, counts, estimates from the original definitions, and boolean annotations. Input and output schema summaries count properties, required entries, and maximum nesting depth (root = 1), without following references. The keyed fingerprints can flag description and supported schema-shape changes: for example, a property rename or type change, but not an `enum`, `const`, or default change. Only local reference paths are considered. A tool rename appears as a removal and addition; changing the project key starts a new comparison series.

```json
--8<-- "examples/orders-server/outputs/17-inspect-telemetry.json"
```

### Resolve names on the runner

For a local ID-to-name lookup, add `--local-lookup` with a new file in a private directory:

```bash
mcph server inspect orders --json --redact \
  --local-lookup "$RUNNER_TEMP/inspect-names.json" > inspect.json
```

The lookup maps opaque IDs to real names under `target`, `tool`, or `rule`, as applicable. Keep it out of uploads, artifacts, caches, and shared logs. A removed item may not have a name in the current run's lookup; show its ID if you don't have the baseline lookup. Only publish resolved names if the audience may see them.

Upload **only JSON stdout**. Stderr and server logs are not redacted and must not be merged into the upload. Counts, token estimates, and changes within a project remain visible in the artifact; review those before sharing.

A downstream consumer should validate the artifact against the schema and compare runs only within the same project when `kind`, `key_id`, `schema_version`, and `fingerprint_version` match. For token deltas also require the same `token_estimator_version`. These formats are for telemetry consumers; `mcph server diff` and `mcph doctor diff` still read their ordinary JSON formats. For the other redacted export, see [Doctor telemetry](../doctor/export.md#share-redacted-json).

---

## Exporting token metrics (`--metrics`)

Use `--metrics` for a plain-text report with one `key value` pair per line: tool count, total estimated definition tokens, and one definition-token value per tool. This does not run any tools. Add `--profile` to run examples marked `profile: true` and include the summed estimated reply tokens for the server and each sampled tool:

```console
--8<-- "examples/inspector/outputs/12-inspect-metrics.txt"
```

Redirect stdout to `metrics.txt` to save just the metric lines. Reply values appear immediately after their corresponding definition values. When a tool has no samples, its reply metric is absent. If a selected sample fails or can't be estimated, `mcph` warns on stderr and omits both that tool's reply metric and the server-wide reply total. Compare reply totals across runs using the same examples and inputs.

To display changes in a GitLab merge request, publish `metrics.txt` as a [metrics report artifact](https://docs.gitlab.com/ci/testing/metrics_reports/) in both branch pipelines. For example, with `mcph` installed and the job running from the repository root:

```yaml
inspect_mcp:
  script:
    - mcph -c examples/inspector/mcph.yaml server inspect orders --metrics > metrics.txt
  artifacts:
    reports:
      metrics: metrics.txt
```

Metrics show changes in tool count and estimated token footprint. Keep using JSON snapshots and `server diff` to see schema and tool definition changes, even when their token estimates stay the same.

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
