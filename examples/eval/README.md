# eval

The example behind the pages on [evals](https://github.com/mcp-harness-labs/mcph/blob/main/docs/evals/running.md): `mcph eval` runs the tasks of a suite with an agent (`claude`, `codex`) against the `orders` server, as often as you say, checks every session, has a judge answer a rubric, and writes a report that `mcph eval report print` and `mcph eval report diff` read.

```bash
pip install mcph "mcp>=2"                  # and `claude`, installed and signed in (`codex` for the second suite)
cd examples/eval
mcph eval estimate orders                                   # inspect the configured plan, no agent/judge calls
mcph eval run orders --dry-run --task where-is-my-order     # tune the plan, no agent/judge calls
mcph eval run orders --report reports/base.json            # live eval; costs plan or API credit
mcph eval report print reports/base.json
mcph eval report diff reports/base.json reports/head.json
mcph eval report print reports/base.json --metrics --by-task > eval-metrics.txt
```

The last command exports [GitLab metrics](outputs/14-report-metrics.txt) from the saved report, without calling a model. Omit `--by-task` for just the verdict, trace counts, and overall pass rate.

| File | What it is |
|---|---|
| `mcph.yaml` | One server, `orders`, which is the server of [`../orders-server`](../orders-server). `eval:` has a judge (`claude` on `haiku`) and two suites that use the same file: `orders` (the agent `haiku`, every task twice) and `orders-compare` (`haiku` and `codex` on `gpt-6-luna`, side by side). |
| `suites/orders.yaml` | Two tasks, the checks of what they expect, and the rubric `order-handling`. |
| `broken-server.py`, `broken.yaml` | The same project with a fault: the server cannot look an order up. It is the "after" of `mcph eval report diff`, `mcph -c broken.yaml eval run orders`. |
| `reports/` | The two earlier reports that `mcph eval report diff` compares (`base.json` and `head.json`), plus `observed.json`, produced offline from the committed trace to show the new saved runtime measurements. |
| `traces/cancel-an-order.jsonl` | The recorded session of one run, so that a trace can be held against the suite without an agent: `mcph eval run suites/orders.yaml --task cancel-an-order --trace traces/cancel-an-order.jsonl`. |
| `outputs/` | What `mcph` printed, as `record.sh` recorded it. The first line of each is the command. The [live Markdown diff](outputs/9-report-diff-markdown.txt) shows measured agent and judge usage and cost. `0-eval-estimate.txt` and `0-eval-dry-run.txt` inspect the local server without running agents or judges. The long outputs are also cut in parts (`1a`, `1b`, `1c`, ...) that the pages show. |
| `replay-base.yaml`, `replay-head.yaml`, `suites/runtime.yaml` | Two offline replays of committed orders traces for the same task, with one run in the base and two in the head. The [recorded Markdown diff](outputs/12-runtime-diff.md) shows the footprint per run; replay cannot recover the original agent's usage. The [recorded JSON diff](outputs/13-report-diff.json) is the comparison artifact from a failing regression gate (`--json --fail-on-regression`). |
| `record.sh` | Records `outputs/`, `reports/` and `traces/` again. Use `./record.sh --reports-only` to re-record the report print/diffs and the observed-footprint runs from committed reports and traces without model calls. The full script's two pre-flight commands make no agent/judge calls; its **later live runs** include about ten sessions of `claude` (`--model haiku`) and one of `codex` (`gpt-6-luna`), and the judge. They use your plan or credit: a few cents all in all. |

The outputs are what one run said on one day, with the versions of the clients that were installed: the times, costs and answers differ from run to run, and so do the verdicts of the judge. What a judge answered is kept in `.mcph/judge/`, so a second run of `record.sh` on the same machine asks it less (and says `from the cache`): delete that folder for a fresh start.
