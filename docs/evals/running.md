# Running Evals

[`mcph agent test`](../agents/client-test.md) asks a real client one question. **`mcph eval run` asks it many, as often as you want, and says what held.** You write the questions down as **tasks** in a suite file, with what each should do, and `mcph eval run` runs every task with an agent that has your server as its only tool, checks every session, and prints which tasks passed. The same suite can be run again after you change the server, a description or the model, and the two results compared: that is how you notice that something that worked has stopped.

An agent does not do the same thing every time, so an eval is built for that: a task can be **repeated** and has to pass **often enough**, runs can be spread over several agents and models (see [Repeats & Matrix](repeats.md)), and what no check can see, such as whether the answer is true, is scored by a **judge** ([Rubrics](rubrics.md), [Judges](judges.md)).

!!! note "It runs real agents, so it costs something"
    Every run of a task is a real session of a client, and every judgment is a call of a model, on your plan or your API credit. Before the first run `mcph eval` says how many runs there are and the most they can cost with `claude`. The runs on these pages use small models (`haiku` for `claude`, `gpt-6-luna` for `codex`) and cost about a cent each.

## A project

The pages use [`examples/eval`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/eval). **Every output of the pages is a file of that folder**, recorded from a real run by `record.sh`. It has the server of the [quick start](../index.md#quick-start), a `mcph.yaml` with an `eval:` section, and a suite file:

```yaml title="examples/eval/mcph.yaml"
--8<-- "examples/eval/mcph.yaml"
```

```yaml title="examples/eval/suites/orders.yaml"
--8<-- "examples/eval/suites/orders.yaml"
```

- **The suite file** says what the tasks are and what should hold: [Suite Files](suites.md), and the rubric at its top: [Rubrics](rubrics.md).
- **`eval: suites:`** says how a suite file is run: against which server, with which agents, how many times: [Repeats & Matrix](repeats.md) and [Eval Runners](runners.md). The same file can be listed twice, to run it in two ways, as here.
- **`eval: judges:`** names the model that answers the rubrics: [Judges](judges.md).

## Running

```console
$ mcph eval run                           # every suite of eval: suites:, each in every cell of its matrix
$ mcph eval run orders                    # only this suite (the names of one or several)
$ mcph eval run --task where-is-my-order  # only the tasks with this id
$ mcph eval run --trace FILE_OR_DIR       # check recorded session(s) or directory offline instead of running live agents
```

The `-c` of `mcph` can be passed anywhere (`mcph -c other/mcph.yaml eval run ...` or `mcph eval run -c other/mcph.yaml ...`). This is the suite `orders` of the project, two tasks twice each. The first lines go to the standard error, as the runs are made:

```console
--8<-- "examples/eval/outputs/1a-eval-orders-progress.txt"
```

The first line is the plan: how many runs, and the most the runs of `claude` can cost (the `max_budget_usd` of every run, which a runner can set), then how many judgments follow. The runs are made one after the other, and then all the rubrics are judged together.

### Inspecting the plan before running

`mcph eval estimate [SUITE...]` is a simple overview of the configured suites: exact planned runs, maximum rubric judgments (including judge samples), and the current estimated tool-definition footprint of each target. It takes suite names but no tuning flags. To try a different task, agent, model, target, repeat count, judge, or batch setting **without executing the eval**, use `mcph eval run [SUITE...] --dry-run` and the normal run options. For example, from `examples/eval`, this is the output of `mcph eval estimate orders`:

```console
--8<-- "examples/eval/outputs/0-eval-estimate.txt"
```

To try the same suite with one task and one repeat without running an agent or judge:

```console
--8<-- "examples/eval/outputs/0-eval-dry-run.txt"
```

#### Sharing a redacted plan

`mcph eval estimate --json --redact` writes the plan without names: for each cell, keyed IDs of the suite and cell, the planned runs and tasks, the maximum judgments, and the tool count and estimated schema tokens of its target (`null` for a replay). It follows the [eval estimate telemetry schema](../schemas/eval-estimate-telemetry.schema.json). The key, the upload rules and `--local-lookup` are as for [redacted inspection JSON](../inspect/export.md#sharing-redacted-json); the lookup maps IDs under `suite` and `cell`.

```bash
mcph eval estimate orders --json --redact > estimate.json
```

```json
--8<-- "examples/eval/outputs/16-estimate-telemetry.json"
```

The command **does connect to or start the selected MCP servers** to ask for their current tools (the server may have side effects on startup or listing). It does **not** run agents or judges, submit batches, create traces, or write reports. `~` means a heuristic estimate of each tool definition as exposed to the client, *not* provider-reported input tokens or a cost forecast; it does not multiply schema size by turns. The dollar figures above are configured `max_budget_usd` **caps** for Claude runs and judgments, not an estimate of actual spend. Cached answers, duplicate requests and checks that need no judgment may reduce the number of judge calls. A replay-only plan does not contact servers. If a selected server cannot be inspected, the estimate exits with code `2` instead of showing partial results.

## Reading the result

The result goes to the standard output when everything is done. **A run is written out as one block**: how it went, what the agent answered, and every check with `OK`, `FAIL`, `SKIP` (the trace lacks what the check needs) or `OFF` (the suite switched it off). The first run of `where-is-my-order` has one failed check, a rubric:

```console
--8<-- "examples/eval/outputs/1b-eval-orders-one-run.txt"
```

The agent called `get_order` and answered "shipped", so the checks of the task hold. The judge, though, found a statement in the answer that no tool result gave (the line under the failure quotes it), and the rubric treats that as serious: [Rubrics](rubrics.md) explains how the score and the verdict come about. A run that passes, of a task that is repeated, is written as two lines (how it went, and the answer), because there are many of them; a task that is run once is written out in full.

The blocks are followed by the **grids**, which are what to read first when there are many runs, and the line of the judge:

```console
--8<-- "examples/eval/outputs/1c-eval-orders-grids.txt"
```

- The first grid is how each task did in each cell: `passed/runs` for a task that is repeated, and `OK` or `FAIL` for one that is not. `FAIL` is added when the task did not pass: the pass rate it asked for was not reached. The suite asks for `pass_rate: 0.5`, so one pass out of two would suffice. In this recording `where-is-my-order` failed both runs: see [Repeats & Matrix](repeats.md#repeats-and-the-pass-rate).
- The second grid is the mean score of each rubric of each task: [Rubrics](rubrics.md#the-mean-score).
- The line of the judge says what the judging cost, and how many judgments it was not asked for: a judgment is kept in `.mcph/judge/`, so the same session is not judged twice ([Judges](judges.md#the-cache)).
- The last lines count the **traces that failed**, and say where the report is.

??? example "The whole output"

    ```console
    --8<-- "examples/eval/outputs/1-eval-orders.txt"
    ```

### What `mcph` writes

- **A trace of every run**, `.mcph/traces/<run>-<suite>-<cell>-<task>-r<n>.jsonl`, next to `mcph.yaml` and out of Git. It is exactly the trace of [Inspecting Traces](../proxy/traces.md): `mcph trace print FILE` shows what the agent did.
- **A report of the whole run**, a JSON file (its format is on [Run Report](../reference/run-report.md)), `.mcph/evals/<run>-<suites>.json`, or the file of `--report FILE`. It saves the observed client-facing `tools/list` footprint, tool reply-frame bytes, and whatever agent and judge usage was actually reported. `mcph eval report print FILE` prints these again even without the traces; `mcph eval report diff` compares outcomes and scores and shows comparable per-run runtime measurements ([Printing Reports](report-print.md), [Comparing Reports](report-diff.md#runtime-measurements)). `--junit FILE` also writes JUnit XML, for the test reports of CI.

### What `mcph` does for each run

It does what `mcph agent test` does ([Interactive Testing](../agents/client-test.md#what-mcph-does-for-each-run)): it writes a client configuration with one entry that starts `mcph proxy` for the target, runs the agent in an empty directory in the [sandbox](../agents/sandbox.md#the-sandbox), waits for the proxy to end the trace, and holds the trace against the checks, with the answer of the agent for the `answer` check. Ctrl-C, or the time running out, stops the agent and everything it started.

## Options

| Option | What it does |
|---|---|
| `SUITE...` | The suites to run: their names in `eval: suites:`, in the order given. Without any, all of them. With `--trace`, the suite whose checks the trace is held against: a name or a suite file. |
| `--task ID` | Only the tasks with this id. With `--trace`, the task whose expectations the trace is held against. |
| `--agent NAMES`, `--model NAMES`, `--target NAMES` | Run with these agents, models and servers instead of the matrix of the suite ([Repeats & Matrix](repeats.md#the-matrix)). |
| `--repeat N` | Every task N times in each cell, whatever the suites and the tasks say. |
| `--judge NAME`, `--no-judge`, `--no-cache`, `--require-scores` | What happens to the rubrics: [Judges](judges.md). |
| `--trace PATH` | A recorded trace file or directory to check, instead of running tasks with live agents. Repeat it for several. See [Recorded traces](suites.md#recorded-traces) and [Eval Runners](runners.md#offline-trace-replay). |
| `--dry-run`, `--timeout SECONDS` | Inspect current tools and show the plan without running agents or judges; `--timeout` limits each server inspection. `--dry-run` cannot be combined with `--trace`, `--report`, or `--junit`. |
| `--report FILE`, `--junit FILE` | Where the results are written. |

## Exit codes

| Code | Meaning |
|---|---|
| `0` | No check failed. For tasks that were run: every task passed in every cell (a task passes when its pass rate is reached, and a run that failed in such a task does not fail the command). A skipped check is not a failure. |
| `1` | A check failed, or a task did not pass in a cell. |
| `2` | It could not run: a suite file, a trace or `mcph.yaml` that cannot be read; an unknown suite, task, runner, judge or target; a task that names a rubric when no judge is chosen; an agent or a judge that is not installed or that breaks the sandbox; a file for `--report` that cannot be written (the results are printed first). The message is on the standard error as `Error: ...`. |

A judge that gives no valid answer is not a failure: its rubric is skipped. `--require-scores` makes it one ([Judges](judges.md#requiring-scores)).
