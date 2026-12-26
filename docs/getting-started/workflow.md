# Developer Workflow

`mcph` helps you move from a server that starts to one that clients can use reliably. You can use each stage on its own; a small change may need only an inspection and a doctor run, while a change to tool behavior may call for a real client session and a repeatable eval. The commands below assume your server is named `orders` in [`mcph.yaml`](configuration.md).

[![Five stages of the developer workflow: explore, verify, observe, evaluate, and gate changes in CI.](../images/dev-workflow-light.jpeg)](../images/dev-workflow-light.jpeg#only-light)
[![Five stages of the developer workflow: explore, verify, observe, evaluate, and gate changes in CI.](../images/dev-workflow-dark.jpeg)](../images/dev-workflow-dark.jpeg#only-dark)

Select the diagram to view it at full size. `mcph eval estimate` reports planned runs and budget caps, not actual token costs.

## 1. Explore what the server offers

```bash
mcph server inspect orders
mcph server inspect orders --profile
```

[Inspector](../inspect/inspector.md) shows the tools, descriptions and parameter schemas a client sees. [Profiler](../inspect/profiler.md) measures their token footprint, so you can spot large schemas before putting them in a client's context.

## 2. Check startup and rules

```bash
mcph doctor run
mcph doctor run --profile
```

[Diagnostic Checks](../doctor/checks.md) starts or connects to each configured server, completes the MCP handshake and checks its tool definitions against the rules in your packs. The second command also shows token footprints. Fix startup errors and rule findings before testing with a client.

## 3. See what a client actually does

To observe an existing MCP client's session, put [`mcph proxy --target orders`](../proxy/proxy.md) between the client and the server. The proxy records a trace of tool listings, calls and responses, which you can read with [`mcph trace print`](../proxy/traces.md). The client must connect through the proxy for it to record traffic.

For a quick prompt with an agent instead, run this from a project with one server (the [client-test example](../agents/client-test.md) uses `orders`):

```bash
mcph agent test --model haiku --prompt "Cancel order 1043 and tell me what happened."
```

[Interactive Testing](../agents/client-test.md) runs a real agent against your server and shows its answer and tool calls. A server can pass `doctor` yet still expose tools that a client misunderstands. Agent runs use a signed-in client and may consume plan or API credit; they are not part of the doctor checks.

## 4. Catch regressions with evals

When you want to check the same tasks again after a change, write an [eval suite](../evals/suites.md) with prompts and expectations, then run it:

```bash
mcph eval estimate orders
mcph eval run orders
```

[Running Evals](../evals/running.md) explains how tasks run against real agents, how results are saved and what they can cost. `mcph eval estimate` shows the planned work before the agent runs. To compare two saved run reports, use [`mcph eval report diff`](../evals/report-diff.md).

## 5. Gate changes in CI

On GitHub, the [mcph Action](../integrations/github/action.md) reports on each pull request what changed compared with `main`, and [Running Evals in GitHub](../integrations/github/evals.md) adds your evals to that report. In any CI, the commands can gate a job themselves:

```bash
mcph doctor run --strict
mcph eval report diff base.json head.json --fail-on-regression
```

`--strict` turns doctor warnings into failures. Report comparison can fail a job when a task that passed in the baseline no longer passes; it needs reports from previous and current eval runs. Run the stages that fit your project: you do not need an agent or an eval suite to use the inspector, doctor or proxy.
