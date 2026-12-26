# Running Evals in GitHub

An [eval](../../evals/running.md) gives an agent your server as its only tool, asks it to do tasks, and checks what it did. With [`mcph-action`](action.md), GitHub runs your evals on each pull request and compares the results with those of `main`. This shows what the tool contracts cannot: for example a new tool that the agent now calls instead of the right one.

This page goes from an MCP server to an **Eval** row on a pull request, with Claude Code as the agent. The report shows eval results only on some [mcph.cloud](https://mcph.cloud) plans.

## Setup

1. Add an [`mcph.yaml`](../../getting-started/configuration.md) to the root of your repository, with your server, the agent that runs the tasks and the suites:

    ```yaml
    # yaml-language-server: $schema=https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph.schema.json
    extends:
      - builtin:core

    servers:
      - name: orders
        transport: stdio
        command: python
        args: ["server.py"]

    agents:
      haiku:
        preset: claude
        model: haiku
        max_budget_usd: 0.10 # per run

    eval:
      suites:
        - name: orders
          path: suite.yaml
          target: orders # the server above
          runner: haiku
          repeat: 3 # a model does not always answer the same way
    ```

2. Write the tasks in the [suite file](../../evals/suites.md), next to `mcph.yaml`:

    ```yaml
    tasks:
      - id: order-status
        prompt: What is the status of order 1042?
        checks:
          - expect_tools: [get_order]
      - id: customer-orders
        prompt: Which orders does the customer alice have?
        checks:
          - expect_tools: [list_orders]
    ```

    With Claude Code installed and signed in, `mcph eval run` tries them on your machine before they run in CI.

3. Create a project key for the report and save it as a repository secret. It never leaves the runner:

    ```bash
    openssl rand -hex 32 | gh secret set MCPH_REDACTION_KEY
    ```

4. Save one Claude credential as a repository secret. Use one of the two: when both are set, Claude Code uses `ANTHROPIC_API_KEY`.

    | Secret | What it is |
    | :--- | :--- |
    | `ANTHROPIC_API_KEY` | An API key of the [Claude Console](https://platform.claude.com/), billed per use. Anthropic [recommends it](https://code.claude.com/docs/en/github-actions) for a secret that a team shares, as it keeps working when its creator leaves. |
    | `CLAUDE_CODE_OAUTH_TOKEN` | A token from `claude setup-token`, valid for one year. It uses the Claude subscription of the person who created it, which must be a paid one. |

    ```bash
    gh secret set ANTHROPIC_API_KEY # asks for the value
    ```

5. Save this as `.github/workflows/mcph.yml`, and replace the setup steps with what your server needs to start:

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

          # The agent that runs the evals.
          - run: npm install -g @anthropic-ai/claude-code

          - uses: mcp-harness-labs/mcph-action@v1
            with:
              config: mcph.yaml
              resolve-names: "true" # names instead of opaque IDs in the report
              run-evals: "true" # calls a model
            env:
              MCPH_REDACTION_KEY: ${{ secrets.MCPH_REDACTION_KEY }}
              ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
              # or: CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
    ```

6. Merge to `main` first: this records the eval baseline. Then open a pull request, and its report has an **Eval** row.

The [mcph Action](action.md) page explains the rest of the report, the inputs of the action, several servers in one repository and what is uploaded.

## Runs and failures

Set the number of runs with `repeat` in `mcph.yaml`, not with `eval-args: --repeat 3`. The action does not pass `eval-args` to `mcph eval estimate`, so the report would show fewer planned runs than were made.

If `mcph eval run` fails or a task does not pass, the job log has the warning `mcph eval run exited ...`. The output of the runs is kept out of the log, as it quotes what the agent answered: run `mcph eval run` on your machine to see it.

The demo server runs evals for its Python server only: see its [`mcph.yaml`](https://github.com/mcp-harness-labs/demo-server/blob/main/python/mcph.yaml), [suite](https://github.com/mcp-harness-labs/demo-server/blob/main/python/suite.yaml) and [matrix workflow](https://github.com/mcp-harness-labs/demo-server/blob/main/.github/workflows/mcph.yml).

## What it costs

Every run calls a model, on each push to a pull request and on each push to `main`. The suite above makes 6 runs each time (2 tasks, 3 times each).

`max_budget_usd` is what one run may cost (default `1`), so these 6 runs are capped at about $0.60. Claude Code applies the cap to its own estimate of the cost, and a run can end slightly above it. With a subscription token, the runs count against the usage limits of the subscription. [Rubrics](../../evals/rubrics.md) add calls of a [judge](../../evals/judges.md), which has its own `max_budget_usd`.

The report shows eval results only on some [mcph.cloud](https://mcph.cloud) plans. The runs are made on your runner, and paid for, also when your plan does not show them.

## Who can use the credential

- **The server under test can read it.** The action starts your server with the environment of the step, so the code of a branch gets the credential.
- **Anyone who can push a branch** to the repository can use the secret in a workflow. Give CI a credential of its own, that you can revoke. For an API key, a Console workspace with a spend limit bounds what it can cost.
- **Pull requests from forks get no secrets**, so their evals cannot sign in. The step still passes, and there is [no report](action.md#running-without-upload).
- **Dependabot** has its own secrets: add both secrets there too.

[`preset: replay`](../../evals/runners.md#offline-trace-replay) needs no credential, but it scores a recorded trace and does not run your server, so it does not catch regressions that a change of the server causes.
