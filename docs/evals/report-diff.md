# Comparing Reports

You changed something: the server, the description of a tool, the model, the prompt of a task. Did it break anything that passed before? `mcph eval` writes what a run came to into a report ([Running Evals](running.md#what-mcph-writes)), and **`mcph eval report diff BASE HEAD` compares two of them**, the one from before the change and the one from after, and says which tasks stopped passing.

The example has the two. `reports/base.json` is the run of [Running Evals](running.md): the `orders` server as it is. For `reports/head.json` the server was made to fail, as if its database were down: `broken-server.py` is the same server whose `get_order` raises an error, and `broken.yaml` is the same `mcph.yaml` with that server in place of the good one. The run is the same suite, with the same agent:

```console
$ mcph -c broken.yaml eval run orders --report reports/head.json
```

```console
--8<-- "examples/eval/outputs/3a-eval-broken-server-grids.txt"
```

In this recording, `where-is-my-order` passed 0 of 2 runs in both reports: the base failed the grounding rubric and the head also encountered a tool error. `cancel-an-order` passed both runs on both sides. The full output shows the progress and checks:

??? example "The whole output"

    ```console
    --8<-- "examples/eval/outputs/3-eval-broken-server.txt"
    ```

## The comparison

```console
--8<-- "examples/eval/outputs/7-report-diff.txt"
```

The tasks of the two reports are compared, a task being told by its suite, its id and its cell. What the comparison says:

- **Regressions:** a task that passed in the base and does not pass in the head. A task passes when its pass rate reaches what is asked of it, so what a suite accepts is not a regression: a fall from `2/2` to `1/2` that the suite allows is listed as another change. For a regression the checks that failed are listed, with how often (`failed in 2 of 2 runs (0 of 2 before)`) and the reason, and for a rubric the criteria that were not met.
- **Improvements:** a task that did not pass and now does.
- **Other changes:** the pass rate changed and the task passes or fails as before. 
- **Score changes:** the mean score of a rubric changed ([below](#scores)).

The last lines count them. The command exits with `0` when the reports could be compared, whatever they say. `--fail-on-regression` makes it **exit with `1` when there is a regression**, which is what a job of CI wants:

```console
--8<-- "examples/eval/outputs/8-report-diff-fail.txt"
```

This example exits with `0`: neither task passed less often, and neither mean score fell. The head's tool error is visible in its run report, but it did not turn a passing task into a failing one.

| Option | What it does |
|---|---|
| `--fail-on-regression` | Exit with `1` when a task that passed does not pass now (and, with `--score-drop`, when a mean score fell that much). |
| `--score-drop X` | Count a fall of the mean score of a rubric by `X` or more (a share of its weight: `0.1` is a tenth) as a regression, though the task still passes. |
| `--require-scores` | Exit with `1` when a rubric in a run of the head was skipped, so that it has no score. |
| `--cell ID` | Compare only the cells with this id, such as `haiku/orders` (repeat it for several). |
| `--markdown` | Write GitHub-flavored Markdown, for a comment of a pull request or `$GITHUB_STEP_SUMMARY`. |
| `--json` | Write versioned JSON for CI or scripts. Cannot be combined with `--markdown`. |

## Scores

A task that names rubrics has a mean score for each in each cell ([Rubrics](rubrics.md#the-mean-score)), and the comparison puts the two reports' means side by side, for every rubric of every task in a cell that both have. The means that are not the same are listed under **Score changes**, with the change; the others are only counted. In this recording, `order-handling` stayed at 0.50 for `where-is-my-order`. A mean of fewer runs is not the same either: `1.00 (1/3)` is not `1.00`.

**A score is the word of a judge, and two scores mean the same only when they were made the same way.** When the judge (its kind and model), the version of the judge prompt or the rubric is not the same in the two reports, the scores of that rubric are **not comparable**: a line above everything says why, the means that differ are listed marked `(not comparable)` and not weighed, and pass and fail are compared as usual. The hash of a rubric covers its threshold and criteria (what they ask, their weights, `required` and `needs`), not its description; the name that `mcph.yaml` gives a judge does not matter.

- **`--score-drop X`** marks a fall of `X` or more as `DROP`, and with `--fail-on-regression` it fails the command like a regression: a rubric can say that a session got worse where no check can. A rise is no drop, and neither are scores that cannot be compared. When no mean can be compared at all, `--score-drop` is an error with exit code `2`: a gate that compares nothing must not pass.
- **`--require-scores`** lists the rubrics of the head that were skipped, with their runs and why, and exits with `1`. A rubric skipped in the base is not listed: it is the head that is held to something.
- A rubric that only one of the reports has a score for (a task that stopped naming it, or ran with `--no-judge`) is listed as *Scores only in the base* or *only in the head* and not compared.

## Runtime measurements

When reports contain saved runtime measurements, the diff shows **per-run averages** for each matched suite, task, and cell, including in `--markdown`. For example, `244 (2/2)` means an average of 244 from both runs. More repeats do not by themselves increase the per-run average. The command reads only the reports; it does not reload traces or call the agent, server, or judge.

- **MCP footprint:** Peak complete, unredacted `tools/list` size is estimated serialized bytes and heuristic tokens, not billed model input. Reply size is the sum of original client-visible tool reply frame bytes per run, including recorded error replies. A run with no calls contributes zero; a call without a saved reply size makes that run's total unknown. A change in observed tool names or definition sizes is noted: the definition-size delta can still be useful, but the diff does not attribute subsequent reply or model usage changes to it. Equal recorded sizes do not prove that two schemas are identical.
- **Agent and judge usage:** Reported input, cached input, and output tokens are separate. CLI-reported USD and locally estimated USD are never combined, and configured caps are not spend. Judge usage is grouped by rubric and reflects new work recorded against it, not the historical spend behind a reused answer. Replay can compare observed footprint, not the original agent's spending.
- **Coverage and comparability:** The averages use only runs with a value. Old reports still compare outcomes and scores, and missing values are not zeros. No delta is shown when coverage is partial or saved evidence indicates an incompatible setup, such as a changed agent/model, target, judge, rubric, or judge cache/batch mode. Pending batches and failed or incomplete judgments are identified; any recorded usage from them is not treated as complete. Run coverage does not certify that a provider reported every counter for every attempt.

Runtime measurements are **informational**. They do not change what `--fail-on-regression`, `--score-drop`, or `--require-scores` check.

This is the recorded diff of two **live** orders evals, with two repeats per task on each side. For `where-is-my-order`, the agent reported an average of 227 → 244 output tokens, and the judge reported 2,880.5 → 1,557. For `cancel-an-order`, the judge reused earlier answers, so there is no new judge spend to compare.

```console
--8<-- "examples/eval/outputs/9-report-diff-markdown.txt"
```

## In a pull request

Use `--markdown` to write GitHub-flavored Markdown, for a pull request comment or a CI job summary. This workflow command fails the job when a task regresses:

```bash
mcph eval report diff base.json head.json --markdown --fail-on-regression >> "$GITHUB_STEP_SUMMARY"
```

Where `base.json` comes from is yours to decide: the report of the run on `main`, kept as an artifact, is the usual choice.

## JSON for CI

Use `--json` when a later CI step or another program needs the comparison data. This CI step writes an artifact from two saved run reports and still fails the job if a task regresses:

```bash
mcph eval report diff base.json head.json --json --fail-on-regression > eval-diff.json
```

A completed comparison writes one JSON document to stdout, with exit code `0` or `1` according to the usual gates. Run the artifact upload step even when a gate fails if you want to keep the diff. Exit code `2` means a usage or comparison error: the diagnostic goes to stderr and no JSON is written. `--cell` filters the JSON just like it filters the other formats.

The output has `schema_version: 1` and follows [eval-report-diff.schema.json](https://mcp-harness-labs.github.io/mcph/latest/schemas/eval-report-diff.schema.json). Readers should ignore unknown fields and reject schema versions they do not support. The main fields are:

| Field | What it contains |
|---|---|
| `base_file`, `head_file` | The paths supplied to the command. |
| `summary` | Counts of matched outcomes by change, score drops, and groups of skipped head scores. |
| `outcomes` | Every matched suite, task, and cell, with run counts, pass rates, thresholds, and change (`regression`, `improvement`, `moved`, or `same`). Regressions include failing checks and unmet rubric criteria. |
| `only_base`, `only_head` | Outcome identifiers that were not matched. |
| `scores` | Every matched rubric, with each side's mean and scored/total run counts, plus any comparability differences. A missing mean or unavailable delta is `null`. `score_drop_threshold` is `null` unless requested. |
| `scores_only_base`, `scores_only_head` | Rubric identifiers present on only one side of a matched outcome. |
| `unscored_head` | Skipped head scores grouped by suite, task, cell, rubric, and reason, with repeat numbers. Always included; only `--require-scores` makes skips fail the gate. |

Each outcome's `runtime` is `null` if neither report has runtime measurements for it. Otherwise each metric is identified by `id` and, for judge metrics, `rubric`; use these rather than the display label. IDs distinguish MCP footprint, agent and judge token counters, and cost provenance (`cli_reported`, `local_estimate`, or `unspecified`). Each side contains its per-run average, the number of runs with a measurement (`known`), the total `runs`, and any coverage `notes`. Setup differences are in `differences`. Unavailable values and deltas are `null`; measured zero is a number.

??? example "JSON recorded from a failing regression gate using offline replay"

    ```json
    --8<-- "examples/eval/outputs/13-report-diff.json"
    ```

## When it cannot compare

It exits with `2` when it could not compare: a file that is not a run report, or of a version this `mcph` does not read; a report without runs that `mcph` made (a report of recorded traces has none); a `--cell` that neither report has; no task in a cell that both have; or a `--score-drop` that is not between 0 and 1.
