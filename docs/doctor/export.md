# Exporting and Comparing Diagnostics

Save Doctor reports to see whether server connections or rule outcomes changed between runs. To compare tool definitions and schemas instead, use [`mcph server diff`](../inspect/export.md#comparing-server-snapshots-mcph-server-diff).

## Save a JSON report

Use `--json` and shell redirection, just like `mcph server inspect --json`. Add [`--target`](checks.md#selecting-servers) to include only the servers you check. Doctor still exits with `1` for failed diagnostics (including warnings with `--strict`), but emits the report. Invalid configuration or target selection exits with `2` without a report. `--profile` is for text output only.

The versioned [Doctor report schema](https://mcp-harness-labs.github.io/mcph/latest/schemas/doctor-report.schema.json) includes the effective rule inventory (rule ID, severity or `off`, pack and version), configured servers with transport and connection status, per-server rule outcomes and findings, and run-wide warnings. JSON omits raw connection errors, server stderr, OAuth challenges and details from uncaught rule exceptions. Review reports before sharing: finding messages and skip reasons can still contain server- or pack-provided text.

## Share redacted JSON

If a CI service only needs to compare results, use `--json --redact`. Set a project-specific `MCPH_REDACTION_KEY` as described in [Sharing redacted JSON](../inspect/export.md#sharing-redacted-json). You can optionally pass `--local-lookup PATH` to resolve opaque IDs on the runner without sharing the lookup.

```bash
mcph doctor run --json --redact > doctor.json
```

The [Doctor telemetry schema](../schemas/doctor-telemetry.schema.json) includes opaque target and rule IDs, connection and rule outcomes, effective severities, and warning/error counts. It omits names, finding messages, skip reasons, and run warning text. A report made with `--target` has `scope: "selected"`; targets not checked are not removals. Doctor still emits the artifact when diagnostics fail with exit `1`. Invalid inputs or a failed export produce no JSON.

```json
--8<-- "examples/orders-server/outputs/18-doctor-telemetry.json"
```

Share only the JSON artifact. Stderr, server logs, and the local lookup are not redacted. The local `doctor diff` command reads ordinary Doctor reports, not redacted telemetry.

## Compare two reports

From the [orders-server example](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server), capture a baseline with [mcph.yaml](https://github.com/mcp-harness-labs/mcph/blob/main/examples/orders-server/mcph.yaml), then run again with [rules.yaml](https://github.com/mcp-harness-labs/mcph/blob/main/examples/orders-server/rules.yaml), which makes the naming rule an error:

```bash
mcph doctor run --json > base.json
mcph -c rules.yaml doctor run --json > head.json  # writes JSON and exits 1
mcph doctor diff base.json head.json
```

The example's recording script uses the same commands with filenames under `outputs/`:

```console
--8<-- "examples/orders-server/outputs/16-doctor-diff.txt"
```

`doctor diff` matches servers by configured name and rules by ID. It reports additions and removals, connection changes, `ran`/`off`/`skipped` transitions, skip reasons, warning and error counts, and changed rule settings or pack versions. `ran` with no findings means the rule passed; `off`, `skipped`, and missing results do not. Finding messages are shown for context, not as identities: changed text alone doesn't establish a new or cleared issue.

The diff needs neither `mcph.yaml` nor running servers. It exits with `0` after a successful comparison, even when diagnostics got worse, or `2` for an unreadable or invalid report. Use [`doctor run --strict`](checks.md#exit-codes) if you want to gate CI on warnings.
