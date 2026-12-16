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
