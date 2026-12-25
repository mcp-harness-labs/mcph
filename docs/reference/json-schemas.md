# JSON Schemas

Use these schemas to validate mcph configuration files and machine-readable output. The links in the table open the schema files for the docs version you are viewing.

| JSON Schema | What it validates | Documentation |
| --- | --- | --- |
| [`mcph.schema.json`](../schemas/mcph.schema.json) | Project configuration (`mcph.yaml`). | [Configuration & Auth](../getting-started/configuration.md) |
| [`mcph-pack.schema.json`](../schemas/mcph-pack.schema.json) | Pack manifest (`mcph-pack.yaml`). | [The pack manifest](../extending/authoring.md#the-manifest) |
| [`eval-suite.schema.json`](../schemas/eval-suite.schema.json) | An evaluation suite YAML file. | [Suite Files](../evals/suites.md) |
| [`tool-examples.schema.json`](../schemas/tool-examples.schema.json) | A direct tool examples YAML file. | [Direct Tool Examples](../inspect/examples.md) |
| [`trace-event.schema.json`](../schemas/trace-event.schema.json) | One event (one line) in a JSON Lines trace, not the whole file. | [Trace Format](trace-format.md) |
| [`run-report.schema.json`](../schemas/run-report.schema.json) | A JSON run report written by `mcph eval`. | [Run Report](run-report.md) |
| [`eval-report-diff.schema.json`](../schemas/eval-report-diff.schema.json) | The JSON comparison written by `mcph eval report diff --json`. | [Comparing Reports: JSON for CI](../evals/report-diff.md#json-for-ci) |
| [`doctor-report.schema.json`](../schemas/doctor-report.schema.json) | A diagnostic report written by `mcph doctor run --json`. | [Save a JSON report](../doctor/export.md#save-a-json-report) |
| [`inspect-snapshot.schema.json`](../schemas/inspect-snapshot.schema.json) | A server inspection snapshot written by `mcph server inspect --json`. | [Exporting full inspection metadata](../inspect/export.md#exporting-full-inspection-metadata-json) |
| [`inspect-diff.schema.json`](../schemas/inspect-diff.schema.json) | A comparison of two inspection snapshots written by `mcph server diff --json`. | [Machine-readable diff export](../inspect/export.md#machine-readable-diff-export-json) |
| [`inspect-telemetry.schema.json`](../schemas/inspect-telemetry.schema.json) | Redacted statistics and change fingerprints from `mcph server inspect --json --redact`. | [Sharing redacted JSON](../inspect/export.md#sharing-redacted-json) |
| [`doctor-telemetry.schema.json`](../schemas/doctor-telemetry.schema.json) | Redacted diagnostic outcomes from `mcph doctor run --json --redact`. | [Share redacted JSON](../doctor/export.md#share-redacted-json) |
| [`eval-telemetry.schema.json`](../schemas/eval-telemetry.schema.json) | Redacted eval results from `mcph eval report print --json --redact`. | [Sharing redacted results](../evals/report-print.md#sharing-redacted-results) |
| [`eval-estimate-telemetry.schema.json`](../schemas/eval-estimate-telemetry.schema.json) | A redacted run plan from `mcph eval estimate --json --redact`. | [Sharing a redacted plan](../evals/running.md#sharing-a-redacted-plan) |

## Latest or pinned URLs

When putting a schema URL in an editor setting or CI job, choose whether to follow releases or match the mcph version you use:

- **Latest** follows the most recently published docs release: <https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-snapshot.schema.json>.
- **Pinned** stays on a specific major.minor docs version: <https://mcp-harness-labs.github.io/mcph/1.0/schemas/inspect-snapshot.schema.json>. Patch releases can update that version's docs and schemas, but the URL won't switch to a newer major.minor version.
