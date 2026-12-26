# mcph Action

[`mcph-action`](https://github.com/mcp-harness-labs/mcph-action) is a GitHub Action that runs `mcph` on your pull requests and reports what changed in your MCP server compared with `main`:

| Row of the report | What it checks |
| :--- | :--- |
| **Contracts & Tokens** | Tools added, removed or changed (descriptions, input schemas) and the estimated tokens of the tool definitions. |
| **Doctor Rules** | New warnings and errors of [`mcph doctor`](../../doctor/checks.md). |
| **Traces & Checks** | [Recorded sessions](../../proxy/traces.md) that pass or fail, when you set `trace-glob`. |
| **Eval** | Regressions of your [eval suites](../../evals/running.md), when you set [`run-evals`](evals.md). Availability depends on your [mcph.cloud](https://mcph.cloud) plan. |

The server can be written in any language: `mcph` talks to it over MCP. It runs on your GitHub runner, and only [redacted telemetry](#privacy) is sent to `api.mcph.cloud`, which stores the baseline of `main` and writes the report.

## Setup

1. Add an [`mcph.yaml`](../../getting-started/configuration.md) for your server to the root of your repository:

    ```yaml
    # yaml-language-server: $schema=https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph.schema.json
    extends:
      - builtin:core

    servers:
      - name: orders
        transport: stdio
        command: python
        args: ["server.py"]
    ```

2. Create a project key and save it as the repository secret `MCPH_REDACTION_KEY`:

    ```bash
    openssl rand -hex 32 | gh secret set MCPH_REDACTION_KEY
    ```

    The key never leaves the runner. A new key starts a new baseline. For pull requests of Dependabot, add it to the Dependabot secrets too.

3. Save this as `.github/workflows/mcph.yml`, and replace the setup steps with what your server needs to start:

    ```yaml
    name: mcph

    on:
      pull_request:
        branches: [main]
      push:
        branches: [main] # records the baseline

    permissions:
      contents: read
      id-token: write # authenticates to api.mcph.cloud; there is no API key
      pull-requests: write # the report comment
      checks: write # the check run

    jobs:
      mcph:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v5

          # What your server needs to start. This is for Python.
          - uses: actions/setup-python@v6
            with:
              python-version: "3.12"
          - run: pip install -r requirements.txt
          # For Node.js, use these two steps instead:
          # - uses: actions/setup-node@v5
          #   with:
          #     node-version: "24"
          # - run: npm ci

          - uses: mcp-harness-labs/mcph-action@v1
            with:
              config: mcph.yaml
              resolve-names: "true" # names instead of opaque IDs in the report
              # trace-glob: traces/*.jsonl # when you have recorded traces
            env:
              MCPH_REDACTION_KEY: ${{ secrets.MCPH_REDACTION_KEY }}
    ```

4. Merge to `main` to record the baseline, then open a pull request. A pull request opened before that has nothing to compare with.

A push to `main` updates the baseline and posts no comment. A pull request gets one report comment, updated on each push, and a check run.

## Several servers

With several servers in one `mcph.yaml`, their tools are compared together, as one [gateway](../../proxy/gateway.md).

To report each server separately, give each one a folder with its own `mcph.yaml` and run the action in a matrix. Each path of `config` has its own baseline, comment and check run:

```yaml
jobs:
  mcph:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false # report every server, also when another one fails
      matrix:
        server: [python, node]
    steps:
      - uses: actions/checkout@v5
      # ... what each server needs to start ...
      - uses: mcp-harness-labs/mcph-action@v1
        with:
          config: ${{ matrix.server }}/mcph.yaml
          trace-glob: ${{ matrix.server }}/traces/*.jsonl
          resolve-names: "true"
        env:
          MCPH_REDACTION_KEY: ${{ secrets.MCPH_REDACTION_KEY }}
```

## Demo server

[`mcp-harness-labs/demo-server`](https://github.com/mcp-harness-labs/demo-server) has the same three-tool server in Python and in Node.js, checked by [one matrix workflow](https://github.com/mcp-harness-labs/demo-server/blob/main/.github/workflows/mcph.yml). Its sample pull requests stay open, so you can read real reports:

| Sample pull request | What changes | Report |
| :--- | :--- | :--- |
| [Compatible change](https://github.com/mcp-harness-labs/demo-server/pull/2) | A longer description and a new optional argument | Warnings, nothing breaking |
| [Breaking change](https://github.com/mcp-harness-labs/demo-server/pull/3) | A renamed argument and a removed tool | Breaking, the check fails |
| [New Doctor warning](https://github.com/mcp-harness-labs/demo-server/pull/4) | A new tool whose name is not `snake_case` | One new Doctor warning |
| [Eval regression](https://github.com/mcp-harness-labs/demo-server/pull/9) | A new `get_order_status` tool takes over from `get_order` | The task goes from 3/3 to 0/3 and the check fails, with no breaking contract change |

This is the comment on the [Doctor warning sample](https://github.com/mcp-harness-labs/demo-server/pull/4) for the Python server, without its footer:

> ### `mcph` PR Report (`python/mcph.yaml`) — ⚠️ 2 Warnings · 0 Breaking
>
> | Category | Status | Summary vs. `main` (`key bddea873`) |
> | :--- | :---: | :--- |
> | **Contracts & Tokens** | ✅ | `4` tools · `1` added · token bloat `+52`<details><summary>Show details</summary>Target `orders` (`192` est. tokens)<br>added `trackShipment`<br>tokens `140` → `192` (+52)</details> |
> | **Doctor Rules** | ⚠️ | `1` new warning<details><summary>Show details</summary>Scope `all`<br>`1` new warnings, `0` new errors on rule `core.tool_name_snake_case`</details> |
> | **Traces & Checks** | ✅ | `1` passed · `0` failed<details><summary>Show details</summary>`1` files checked</details> |
> | **Eval** | ✅ | `2` of `2` tasks pass · no regressions<details><summary>Show details</summary>agent cost per run `$0.0002` → `$0.0003` (+58%)<br>agent tokens per run `96` → `122` (+27%)<br>planned `6` runs · up to `0` judgments<br>cell `haiku/orders`: `6` runs, `140` → `192` schema tokens</details> |

The [Compatible change](https://github.com/mcp-harness-labs/demo-server/pull/2) sample shows how the Eval row reports a change in agent cost, agent tokens and schema tokens when no task regresses.

With `resolve-names`, a removed tool still shows as an opaque ID: its name no longer exists on the runner that would replace it.

## Traces and evals

To get a trace to check, put [`mcph proxy`](../../proxy/proxy.md) between an MCP client and your server, use the server from the client, and commit the file:

```bash
mcph proxy --target orders --trace-out traces/orders.jsonl
```

Then set `trace-glob: traces/*.jsonl`. The action checks the committed file on each run; it does not record it again.

`run-evals: "true"` runs the [eval suites](../../evals/suites.md) of `mcph.yaml`. GitHub's runners have no agent installed or signed in: [Running Evals in GitHub](evals.md) shows the whole setup. `eval-suites` picks suites and `eval-args` passes options to `mcph eval run`.

## Running without upload

With `upload: "false"`, the action only runs `mcph` commands on your runner. **Nothing is uploaded to `api.mcph.cloud`, and there is no pull request comment, check run or job summary.** Nothing is compared with `main`, so no breaking changes are reported.

```yaml
permissions:
  contents: read # id-token, pull-requests and checks are not needed

jobs:
  mcph:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      # ... what your server needs to start ...
      - uses: mcp-harness-labs/mcph-action@v1
        with:
          upload: "false"
          doctor-strict: "true" # fail the step on Doctor errors and warnings
          trace-glob: traces/*.jsonl
```

`MCPH_REDACTION_KEY` is not needed. The action runs these commands, and their usual output, names included, goes to the job log:

| Command | When |
| :--- | :--- |
| `mcph doctor run` | Always, with `--strict` when `doctor-strict` is `true`. |
| `mcph trace check` | When `trace-glob` matches a file. |
| `mcph eval run` | When `run-evals` is `true`. This still calls your models. |

!!! warning "Only `doctor-strict` fails the step"
    Without it, the step passes even when Doctor reports errors, a trace fails or an eval fails: read the job log. `fail-on-breaking` has no effect, because there is no report. An invalid config still fails the step. To gate a job on traces or evals without uploading, run [`mcph trace check`](../../proxy/traces.md) or [`mcph eval run`](../../evals/running.md) as your own step.

The step's `status` output is `skipped_upload`. A pull request from a fork behaves the same way, with the status `skipped_fork`.

## Inputs

| Input | Default | Meaning |
| :--- | :--- | :--- |
| `config` | `mcph.yaml` | Path from the repository root. Each path has its own baseline and comment. |
| `upload` | `true` | `false` runs only the `mcph` commands: nothing is uploaded and no comment is posted. See [Running without upload](#running-without-upload). |
| `doctor-strict` | `false` | Runs Doctor with `--strict` and fails the step when it fails. |
| `trace-glob` | | Recorded traces to check, such as `.mcph/traces/*.jsonl`. |
| `run-evals` | `false` | Runs the eval suites. |
| `eval-suites` | all | Space-separated suite names. |
| `eval-args` | | Extra options for `mcph eval run`. |
| `resolve-names` | `false` | Shows names instead of opaque IDs in the comment and check run. |
| `fail-on-breaking` | `true` | Fails the step when the report's status is `fail`: a breaking change, a new Doctor error, a failed trace or an eval regression. |
| `api-url` | `https://api.mcph.cloud/v1/analyze` | Analyze endpoint. |

## Outputs

| Output | Value |
| :--- | :--- |
| `status` | `pass`, `warn`, `fail`, `quota_exhausted`, `diff_unavailable`, `skipped_fork` or `skipped_upload`. |
| `breaking-changes` | Number of breaking changes; `0` when nothing was compared. |

## When the step fails

| Situation | Step |
| :--- | :--- |
| Status `fail` with `fail-on-breaking` | fails |
| `doctor-strict` and Doctor fails | fails, after the upload |
| Invalid config, missing key or permission, request refused by the API | fails |
| Quota of your plan used up (`quota_exhausted`) | passes |
| API unreachable or in error (`diff_unavailable`) | passes |
| Pull request from a fork (`skipped_fork`) or `upload: false` | passes |

GitHub gives pull requests from forks neither secrets nor an OIDC token, so for them the checks only run on the runner.

## Privacy

- **Uploaded:** opaque IDs (HMAC with your key), counts, fingerprints, token estimates, eval results and costs, the config path, and the commit and pull request numbers. No names, schemas, descriptions or traces.
- **Names:** what `resolve-names` needs stays in a private directory on the runner, removed at the end of the step. Names appear only in the comment and the check run, which anyone who can read the repository can see. The job summary keeps the opaque IDs.
- **Trace failures:** the report shows the tool name and a fixed reason, never the diagnostic message, which can quote argument values.
- **Job log:** when nothing is uploaded (fork or `upload: false`), `mcph` prints its usual report there, names included.

[Sharing redacted JSON](../../inspect/export.md#sharing-redacted-json) explains the redaction itself.

## Requirements

- A Linux or macOS runner.
- The action uses the `mcph` on `PATH` if it is 1.2.2 or newer. Otherwise it installs one into its own environment, so your server's dependencies stay as they are. [Custom rule packs](../../extending/authoring.md) written in Python need your own `mcph`, installed next to them.
