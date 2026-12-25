# Printing Reports

`mcph eval` prints its results once, when the runs are done. The report it writes ([Running Evals](running.md#what-mcph-writes); the format is on [Run Report](../reference/run-report.md)) holds the same, and **`mcph eval report print FILE` prints it again, as `mcph eval` printed it**: the same text, made by the same code. It is for reading a report later, from an artifact of CI or on another machine, without running anything and without an agent.

```console
$ mcph eval report print reports/base.json
```

There is a block for each run (how it went, what the agent answered, every check), then the grids of how each task did in each cell and of the mean scores of the rubrics, the line of each judge, and the count of the traces that failed. This is the report of the first run on [Running Evals](running.md), `reports/base.json` of the example. The first block and the end are shown; the whole output is below them:

```console
--8<-- "examples/eval/outputs/6a-report-print-one-run.txt"
```

```console
--8<-- "examples/eval/outputs/6b-report-print-grids.txt"
```

??? example "The whole output of `mcph eval report print reports/base.json`"

    ```console
    --8<-- "examples/eval/outputs/6-report-print.txt"
    ```

Two things differ from the run. The progress that `mcph eval` writes to the standard error while it runs is not in a report, so it is not printed. And a report that was made from recorded traces (`mcph eval run --trace FILE --report FILE`) is printed as `mcph eval run --trace` printed it.

## Observed runtime footprint

A run report written by this version includes each completed client-visible `tools/list` observation (gateway-exposed names included). The headline uses the **largest complete, unredacted** definition list observed in the trace; a partial, failed or redacted list does not become a zero-sized definition list. Each definition's compact serialized bytes and `~` text tokens are **heuristic footprint estimates**, not original definition wire bytes, provider-billed input tokens, or a per-turn schema tax. A tool reply's frame bytes are the original recorded JSON-RPC response size, including its envelope, **before redaction**. Text-token estimates are omitted when redaction or non-text content prevents a complete text estimate. Missing replies have unknown size. A replay of a trace has the same observed MCP evidence, but no evidence of what the original agent spent.

This output was recorded **offline** from the checked-in example trace. It neither starts a server nor calls an agent or judge; `reports/observed.json` is the resulting saved report, and the next command prints it back from that file:

```console
--8<-- "examples/eval/outputs/10-observed-footprint.txt"
```

```console
--8<-- "examples/eval/outputs/11-observed-report-print.txt"
```

The per-run agent and Claude judge usage lines show only CLI-provided counters and charges; configured budgets are **per-process caps**, never spend. For judges, input/output counts come from the CLI or provider API when supplied; API USD figures are locally estimated from a known model on an official endpoint, not the provider's bill. Custom/local models, missing usage and pending batches have no invented price or tokens. A failed attempt may still report usage; reused judgments have zero *new* spend. Aggregate totals label how many runs or chargeable rubrics supplied a value. Older reports without measurements remain readable and print as before.

`mcph eval report print` shows the results, it does not judge them: it exits with `0` whenever the report could be read, whatever it says. The exit code of `mcph eval` judges, and so does [`mcph eval report diff --fail-on-regression`](report-diff.md). It exits with `2` when it could not read the file: not a run report, or a version of the format that this `mcph` does not read.

## Sharing redacted results

`mcph eval report print run.json --json --redact` writes the results without names, prompts, answers, problems or judge evidence, so that they can be shared and compared. Set `MCPH_REDACTION_KEY` as for [redacted inspection JSON](../inspect/export.md#sharing-redacted-json).

```bash
mcph eval report print run.json --json --redact > eval.json
```

For each task in each cell, the [eval telemetry schema](../schemas/eval-telemetry.schema.json) keeps keyed IDs of the suite, task and cell, the runs and runs passed, the required pass rate, the mean score of each rubric, how many runs failed each check, and the agent cost, new judge cost, and agent input and output tokens. A total is `null` unless every run behind it reported a value. `setup_fingerprint` identifies who judged a rubric and what it asked: compare mean scores only when it is the same. A report of recorded traces has no tasks in cells and cannot be exported.

```json
--8<-- "examples/eval/outputs/15-eval-telemetry.json"
```

`--local-lookup FILE` writes the names of the IDs, under `suite`, `task`, `cell`, `rubric` and `check`, to a new private file. Keep it on the machine. Upload only JSON stdout. Pass rates, costs and token counts remain visible in the artifact; review them before sharing.

## Exporting eval metrics for GitLab

Use `mcph eval report print run.json --metrics > eval-metrics.txt` to export plain `key value` lines from a saved report, without rerunning agents or judges. The summary contains `mcp_eval_passed` (`0` or `1`), `mcp_eval_traces_count`, and `mcp_eval_failed_traces_count`. The overall `mcp_eval_pass_rate` is passing traces divided by total traces (on a `0`–`1` scale), with every trace weighted equally, including repeats. It is omitted when there are no traces. The rate is separate from the verdict: a repeated task can meet its configured pass-rate threshold even if some traces failed.

Add `--by-task` to include one additional pass-rate metric per suite, task, and matrix cell. Each value is the number of runs that passed divided by the number of runs in that cell, on a `0`–`1` scale. Keys include the suite, task, runner, configured model (if any), and target, so changes to any of those identify a different metric. The breakdown is sorted by metric key. In keys, non-alphanumeric UTF-8 bytes are escaped as `_xx` (for example, `-` becomes `_2d` and `_` becomes `_5f`). A trace-only report without task outcomes still exports just the summary.

```console
--8<-- "examples/eval/outputs/14-report-metrics.txt"
```

Publish the file as a [GitLab metrics report](https://docs.gitlab.com/ci/testing/metrics_reports/) in both the source and target branch pipelines to compare results in the merge request widget. With `mcph` installed and `orders` configured as a suite:

```yaml
eval_orders:
  script:
    - |
      eval_status=0
      mcph eval run orders --report run.json || eval_status=$?
      metrics_status=0
      if [ "$eval_status" -eq 0 ] || [ -s run.json ]; then
        mcph eval report print run.json --metrics --by-task > eval-metrics.txt || metrics_status=$?
      fi
      if [ "$eval_status" -ne 0 ]; then
        exit "$eval_status"
      fi
      exit "$metrics_status"
  artifacts:
    reports:
      metrics: eval-metrics.txt
```

The job still exports metrics if the eval failed but saved a report, then exits with the eval's original status. If the eval passed but export failed, the job fails with the exporter's status. GitLab uploads report artifacts even when the job fails.
