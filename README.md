# mcph

[![PyPI](https://img.shields.io/pypi/v/mcph)](https://pypi.org/project/mcph/)
[![Python versions](https://img.shields.io/pypi/pyversions/mcph)](https://pypi.org/project/mcph/)
[![Coverage](https://raw.githubusercontent.com/mcp-harness-labs/mcph/python-coverage-comment-action-data/badge.svg)](https://github.com/mcp-harness-labs/mcph/tree/python-coverage-comment-action-data)
[![Documentation](https://img.shields.io/badge/docs-latest-blue.svg)](https://mcp-harness-labs.github.io/mcph/latest/)

Inspect tool schemas and token footprints, run pre-flight diagnostics, watch a real client, and measure whether an agent succeeds.

**MCP Harness** (`mcph`) is a language-agnostic CLI toolkit for developing, testing, and auditing MCP servers—whether run locally (Python, TypeScript/Node.js, Go, Rust, Java, C#, or standalone binaries) or accessed via external HTTP endpoints.

Each stage works independently or together as a pipeline:

- **Inspect** (`mcph server inspect`) — explore tool schemas and measure token consumption.
- **Check** (`mcph doctor`) — validate handshakes, tool definitions, and organizational rules in CI.
- **Proxy** (`mcph proxy`) — record live client-server traffic or unify multiple servers behind one gateway.
- **Eval** (`mcph eval`) — run real agents against task suites and score regressions.

Shareable **packs** bundle `doctor` rules and `eval` rubrics so every team's servers meet the same quality bar, regardless of implementation language.

On GitHub? [Check every pull request](#7-check-every-pull-request-on-github), evals included.

## Install

```bash
pip install mcph                # Python 3.12+
uvx mcph --help                 # or run directly without installing
pip install 'mcph[gateway]'     # with multi-server gateway support
```

CI runs the test suite on Ubuntu with Python 3.12, 3.13, 3.14, and 3.15. Native Windows is not supported; on Windows, run `mcph` inside WSL2.

## Quick start

### 1. Initialize
`mcph` works with MCP servers implemented in **any language**. Generate a starter `mcph.yaml` for your server:

```bash
mcph init --server-cmd "uv run python src/server.py"
mcph init --template multi-server   # or --template oauth
```

`mcph.yaml` describes your `stdio` (Python, Node.js, Rust, Go, Java, Docker/binary) and `http` servers:

```yaml
# yaml-language-server: $schema=https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph.schema.json
extends:
  - builtin:core               # rules and default rubrics

servers:
  - name: orders
    transport: stdio
    command: uv
    args: ["run", "python", "src/server.py"]
    env_file: .env             # dotenv file for secrets
    env:
      API_KEY: ${API_KEY}      # passed from environment
  - name: search
    transport: stdio
    command: node              # any custom command: Node.js, Rust, Go, binary
    args: ["dist/server.js"]
  - name: docs
    transport: http            # Streamable HTTP server (remote or command-backed local)
    url: http://localhost:8080/mcp
    auth:
      type: bearer
      token: ${DOCS_TOKEN}
```

*Docs:* [Configuration & Auth](https://mcp-harness-labs.github.io/mcph/latest/getting-started/configuration/) · [Environment & Secrets](https://mcp-harness-labs.github.io/mcph/latest/getting-started/environment/) · *Examples:* [`examples/orders-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server), [`examples/orders-with-key`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-with-key), [`examples/docs-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/docs-server)

### 2. Inspect & Profile Token Footprints
In MCP, tool schemas and descriptions are injected into the context window on **every single interaction turn**. Inspect tools, parameters, and analyze token consumption before connecting models:

The default output is Markdown, with tool descriptions shown verbatim in code fences. Here's the first tool from the [recorded inspector example](examples/inspector/outputs/1-inspect.md):

````console
$ mcph server inspect orders
# Server: orders

- Transport: stdio
- Identity: orders-server 1.0.0
- Protocol: MCP 2026-07-28
- Tools:    3 tools, 208 estimated tokens

## get_order (62 tokens)

### Parameters (38 tokens)

  - order_id (string, required)

### Tool Description (10 tokens)

```
Fetch order details by order_id.
```
````

Profile tool schema weight rankings to identify bloated docstrings or deeply nested schemas:

```console
$ mcph server inspect orders --profile
Server:   orders (stdio)
Tools:    3 tools, 940 estimated tokens
Stats:    3572 chars, 412 words, est: 893-1021 tokens

Token Profile:

1. cancel_order  — 410 tokens (43.6%) [█████]
   ├─ stats:        1560 chars, 180 words, est: 390-446 tokens
   ├─ description:  50 tokens
   └─ input_schema: 360 tokens

2. list_orders   — 310 tokens (33.0%) [████]
   ├─ stats:        1180 chars, 140 words, est: 295-337 tokens
   ├─ description:  50 tokens
   └─ input_schema: 260 tokens
```

Export tool count and estimated tokens to a GitLab merge request metrics report: `mcph server inspect orders --metrics > metrics.txt`. Add `--profile` to include reply-token totals from examples marked for profiling.

Compare tool definition and token weight evolution across versions or branches:

```bash
mcph server inspect orders --json > base.json
# ... modify tools or schemas ...
mcph server inspect orders --json > head.json
mcph server diff base.json head.json
```

Add `--strict` to fail CI with exit status `1` if any tool definition changed. The diff is still printed, including with `--json`.

To share stats without sending names or raw schemas, run `mcph server inspect orders --json --redact` with a project key in `MCPH_REDACTION_KEY`. Doctor also supports `--json --redact`. See [Sharing redacted JSON](https://mcp-harness-labs.github.io/mcph/latest/inspect/export/#sharing-redacted-json).

For direct regression checks without a model, point a server's `examples` setting at a YAML file and run `mcph server example check orders`. Use `mcph server example capture orders --output-dir ./captures` to save actual replies for review (add `--force` to replace existing captures). `inspect orders --profile` also measures response size, estimated reply tokens, and latency for cases explicitly marked `profile: true`. Mark only calls that are safe to rerun.

For a running Streamable HTTP server, use its URL instead of a name, with no `mcph.yaml` needed: `mcph server inspect "$MCP_URL" --profile`. Add `--examples-file tool-examples.yaml` to profile replies. Direct example checks and captures take the same URL with `--file tool-examples.yaml`, and the proxy takes `--target "$MCP_URL"`. If the endpoint advertises supported browser OAuth, sign in once with `mcph server login "$MCP_URL"`.

*Docs:* [Inspector](https://mcp-harness-labs.github.io/mcph/latest/inspect/inspector/) · [Tool Token Profiler](https://mcp-harness-labs.github.io/mcph/latest/inspect/profiler/) · [Direct Tool Examples](https://mcp-harness-labs.github.io/mcph/latest/inspect/examples/)

### 3. Diagnose with Doctor
Run automated pre-flight checks to verify startup, MCP handshake, tool naming conventions, and OAuth 2.1 metadata:

```console
$ mcph doctor run
Checking 1 server from /path/to/mcph.yaml

orders
  OK     started in 85 ms (orders-server, MCP 2024-11-05), 3 tools
  WARN   core.tool_name_snake_case: tool 'cancelOrder' is not snake_case (try 'cancel_order')

All servers OK, 1 warning.
```

Use `mcph doctor run --target orders` to check only `orders`, or pass a comma-separated list to check a subset. Pass `--profile` to include tool token footprints in the text output. To compare diagnostics across changes, save each run with `mcph doctor run --json > base.json` (and then `> head.json`), and run `mcph doctor diff base.json head.json` offline. See [Exporting and Comparing Diagnostics](https://mcp-harness-labs.github.io/mcph/latest/doctor/export/).

*Docs:* [Diagnostic Checks](https://mcp-harness-labs.github.io/mcph/latest/doctor/checks/) · [Configuring Rules](https://mcp-harness-labs.github.io/mcph/latest/doctor/rules/) · [OAuth & Auth Checks](https://mcp-harness-labs.github.io/mcph/latest/doctor/auth/) · *Examples:* [`examples/orders-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server), [`examples/oauth-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/oauth-server)

### 4. Test with a real agent
Ask an agent to use your server in a safe sandbox — no suite configuration needed:

```console
$ mcph agent test --agent claude --prompt "Where is order 1042?"
mcph agent test: running claude against orders: at most 120 s, 10 turns, $1
Ran claude in 3.8 s, exit code 0, 2 turns, $0.0068

Answer:
  Order 1042 has shipped.

Tools offered to the client (3): get_order, list_orders, cancelOrder

Tool calls (1: 1 ok):
  seq 13  orders.get_order {"order_id":"1042"}
          ok, 1.5 ms, 274 B: Order 1042: shipped

Problems: none

7 checks passed, 2 off.
```

*(You can also use `--agent codex`.)*

*Docs:* [Interactive Testing](https://mcp-harness-labs.github.io/mcph/latest/agents/client-test/) · [The Sandbox & Presets](https://mcp-harness-labs.github.io/mcph/latest/agents/sandbox/) · *Example:* [`examples/client-test`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/client-test)

### 5. Record traffic & gateway
Place `mcph proxy` between your MCP client (Cursor, Claude Desktop, VS Code) and server to record `.jsonl` traces, or serve multiple servers behind one gateway:

```bash
# In client configuration (stdio proxy):
mcph proxy -- uv run python src/server.py
mcph proxy --target gateway    # serve all servers in mcph.yaml behind one endpoint (needs mcph[gateway])
```

Whenever `mcph` starts an HTTP server from `command:` in `mcph.yaml`, it saves the server's stdout and stderr to a per-launch file in `.mcph/logs/<server>/` next to the config and prints the path on stderr. The proxy also streams those logs to stderr by default; `--no-server-logs` turns off streaming, not file capture.

Inspect recorded traces and get session insights:

```console
$ mcph trace print .mcph/traces/orders.jsonl
Trace 20261203T184059Z-26cea3 (.mcph/traces/orders.jsonl)
  recorded by mcph 0.6.0; complete: 8 messages in 381 ms
  server: python src/server.py (stdio, 3 tools)
  client: demo-client 1.0, MCP 2026-07-28

Tools offered to the client (3): get_order, list_orders, cancelOrder
Requests of the client: server/discover 1, tools/list 1, tools/call 2

Tool calls (2: 2 ok):
  seq 5  orders.get_order {"order_id":"1042"}
         ok, 0.9 ms, 270 B: Order 1042: shipped
  seq 7  orders.cancelOrder {"order_id":"1043"}
         ok, 0.8 ms, 274 B: Order 1043: cancelled

Problems: none

$ mcph trace check .mcph/traces/*.jsonl
✓ .mcph/traces/orders.jsonl (valid: 8 messages in 381 ms)
All 1 traces passed.
```

*Docs:* [Proxy & Relays](https://mcp-harness-labs.github.io/mcph/latest/proxy/proxy/) · [The Gateway](https://mcp-harness-labs.github.io/mcph/latest/proxy/gateway/) · [Inspecting Traces](https://mcp-harness-labs.github.io/mcph/latest/proxy/traces/) · [Trace Format](https://mcp-harness-labs.github.io/mcph/latest/reference/trace-format/) · *Examples:* [`examples/client`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/client), [`examples/gateway`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/gateway)

### 6. Continuous evals in CI & Offline Replay
Run multi-turn test suites against your server across models and repeated trials, or evaluate recorded `.jsonl` traces offline without LLM agent execution:

```console
$ mcph eval run
mcph eval: 4 runs: orders: 1 cell (haiku/orders) x 2 tasks x 2 repeats

Results of each task of orders in each cell:
                     haiku/orders
  where-is-my-order  1/2
  cancel-an-order    2/2

Mean scores of each task of orders in each cell:
                                     haiku/orders
  where-is-my-order  order-handling  0.75
  cancel-an-order    order-handling  0.75

Judge haiku: 4 rubrics judged, $0.0356, 4,097 tokens out.
1 of 4 traces failed.
```

Before running a matrix, use `mcph eval estimate [SUITE...]` for a simple overview of planned runs, upper-bound judge calls, and the selected servers' current tool-schema footprint; use `mcph eval run --dry-run` to tune it with run options **without running agents or judges**. Inspection does contact/start MCP servers; schema tokens are heuristic, not billed usage or a USD forecast. [Details](https://mcp-harness-labs.github.io/mcph/latest/evals/running/#inspecting-the-plan-before-running).

Evaluate historical traces offline with `mcph eval run --trace .mcph/traces/` or configure golden regression suites with `preset: replay`. Each saved run report also records observed client-visible tool definitions, original tool-reply frame sizes, and available agent/judge token counts and spend with provenance. `mcph eval report print FILE` reproduces the measurements without the traces; heuristic tool tokens are **not** billed model tokens, and budget caps are **not** spend. [Recorded offline example](https://mcp-harness-labs.github.io/mcph/latest/evals/report-print/#observed-runtime-footprint).

Compare run reports to gate CI on task or rubric regressions. The diff also shows per-run runtime measurements where saved; changes in footprint, usage, and cost are informational and do not fail CI:

```bash
mcph eval report diff .mcph/evals/base.json .mcph/evals/head.json --fail-on-regression
```

Add `--json` to save a [versioned diff for CI](https://mcp-harness-labs.github.io/mcph/latest/evals/report-diff/#json-for-ci), even when a regression fails the gate.

For GitLab merge requests, export the verdict, trace counts, and overall pass rate from a saved report with `mcph eval report print run.json --metrics > eval-metrics.txt`. Add `--by-task` for pass rates per task and matrix cell. [Publish the metrics without masking eval failures](https://mcp-harness-labs.github.io/mcph/latest/evals/report-print/#exporting-eval-metrics-for-gitlab).

*Docs:* [Running Evals](https://mcp-harness-labs.github.io/mcph/latest/evals/running/) · [Suite Files](https://mcp-harness-labs.github.io/mcph/latest/evals/suites/) · [Eval Runners & Replay](https://mcp-harness-labs.github.io/mcph/latest/evals/runners/#offline-trace-replay) · [LLM Judges](https://mcp-harness-labs.github.io/mcph/latest/evals/judges/) · [Comparing Reports](https://mcp-harness-labs.github.io/mcph/latest/evals/report-diff/) · *Example:* [`examples/eval`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/eval)

### 7. Check every pull request on GitHub
The recommended path on GitHub is [`mcph-action`](https://github.com/mcp-harness-labs/mcph-action): each pull request gets a report of what changed in your MCP server compared with `main`. `mcph` runs on your runner and only redacted telemetry is uploaded.

1. **Add the action.** It reports tool contracts and tokens, Doctor findings and recorded traces:

   ```yaml
   - uses: mcp-harness-labs/mcph-action@v1
     with:
       config: mcph.yaml
     env:
       MCPH_REDACTION_KEY: ${{ secrets.MCPH_REDACTION_KEY }}
   ```

2. **Add evals.** Write tasks for an agent, and the report also shows the ones that stopped passing. With Claude Code:

   ```yaml
   - run: npm install -g @anthropic-ai/claude-code
   - uses: mcp-harness-labs/mcph-action@v1
     with:
       config: mcph.yaml
       run-evals: "true" # calls a model
     env:
       MCPH_REDACTION_KEY: ${{ secrets.MCPH_REDACTION_KEY }}
       ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
   ```

*Docs:* [mcph Action](https://mcp-harness-labs.github.io/mcph/latest/integrations/github/action/) (setup and permissions) · [Running Evals in GitHub](https://mcp-harness-labs.github.io/mcph/latest/integrations/github/evals/) · *Example:* [`demo-server`](https://github.com/mcp-harness-labs/demo-server)

## Key features & documentation

Full guides, architecture details, and verified examples are on the **[Documentation Site](https://mcp-harness-labs.github.io/mcph/latest/)**. Start with the [Developer Workflow](https://mcp-harness-labs.github.io/mcph/latest/getting-started/workflow/) to see how inspection, diagnostics, client traces, and evals fit together.

- **[Server Diagnostics (`mcph doctor`)](https://mcp-harness-labs.github.io/mcph/latest/doctor/checks/)**
  Pre-flight checks for `stdio` and Streamable HTTP servers. Validates handshake latency, tool schemas, RFC 9728 protected resource metadata, and OAuth 2.1 authorization servers (including automated `client_credentials` M2M).  
  *Docs:* [Diagnostic Checks](https://mcp-harness-labs.github.io/mcph/latest/doctor/checks/) · [OAuth & Auth](https://mcp-harness-labs.github.io/mcph/latest/doctor/auth/) · *Examples:* [`examples/orders-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server), [`examples/oauth-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/oauth-server)

- **[Traffic Recorder & Gateway (`mcph proxy`)](https://mcp-harness-labs.github.io/mcph/latest/proxy/proxy/)**  
  Transparent proxy for debugging real client-server conversations. Records `.jsonl` session traces with automatic secret redaction. Combine multiple backend servers under a single endpoint with [`mcph proxy --target gateway`](https://mcp-harness-labs.github.io/mcph/latest/proxy/gateway/).  
  *Docs:* [Proxy & Relays](https://mcp-harness-labs.github.io/mcph/latest/proxy/proxy/) · [The Gateway](https://mcp-harness-labs.github.io/mcph/latest/proxy/gateway/) · [Trace Format](https://mcp-harness-labs.github.io/mcph/latest/reference/trace-format/) · *Examples:* [`examples/client`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/client), [`examples/gateway`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/gateway)

- **[Single-Prompt & Matrix Evals (`mcph eval run`, `mcph agent test`)](https://mcp-harness-labs.github.io/mcph/latest/evals/running/)**  
  Execute tasks with sandboxed Claude or Codex runners. Run matrix sweeps across models and targets, measure pass^k with repeats, and enforce session-level tool constraints.  
  *Docs:* [Running Evals](https://mcp-harness-labs.github.io/mcph/latest/evals/running/) · [Suite Files](https://mcp-harness-labs.github.io/mcph/latest/evals/suites/) · [Interactive Testing](https://mcp-harness-labs.github.io/mcph/latest/agents/client-test/) · *Examples:* [`examples/client-test`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/client-test), [`examples/eval`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/eval)

- **[Rubrics & LLM Judges](https://mcp-harness-labs.github.io/mcph/latest/evals/rubrics/)**  
  Score qualitative agent behavior with weighted binary criteria. Customize standard pack rubrics with suite-level `extends:` (threshold overrides, adjusted weights, or appended domain criteria). Evaluate honesty, tool efficiency, and failure recovery with cached LLM judges, direct HTTP APIs, local Ollama models, and provider Batch APIs (50% discount).  
  *Docs:* [Rubrics](https://mcp-harness-labs.github.io/mcph/latest/evals/rubrics/) · [Judges](https://mcp-harness-labs.github.io/mcph/latest/evals/judges/) · *Examples:* [`examples/eval`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/eval), [`examples/eval-batch`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/eval-batch)

- **[Harness Packs](https://mcp-harness-labs.github.io/mcph/latest/extending/packs/)**  
  Package and distribute custom diagnostic rules (in Python or declarative YAML), evaluation rubrics, and custom eval check hooks across your team or organization using `extends` (local folders, `builtin:core`, or Git repositories). Find official and community packs in the [mcph-packs repository](https://github.com/mcp-harness-labs/mcph-packs).  
  *Docs:* [Using Packs](https://mcp-harness-labs.github.io/mcph/latest/extending/packs/) · [Authoring Packs](https://mcp-harness-labs.github.io/mcph/latest/extending/authoring/) · *Example:* [`examples/acme-pack`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/acme-pack)


- **[CLI Reference](https://mcp-harness-labs.github.io/mcph/latest/getting-started/cli/)**  
  Complete reference for all CLI commands, options, and exit codes.  
  *Docs:* [CLI Reference](https://mcp-harness-labs.github.io/mcph/latest/getting-started/cli/)

## Links

- **Documentation:** https://mcp-harness-labs.github.io/mcph/latest/
- **Community Packs:** https://github.com/mcp-harness-labs/mcph-packs
- **JSON Schemas:** https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph.schema.json (and [eval-suite.schema.json](https://mcp-harness-labs.github.io/mcph/latest/schemas/eval-suite.schema.json), [mcph-pack.schema.json](https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph-pack.schema.json))
- **Examples:** https://github.com/mcp-harness-labs/mcph/tree/main/examples
- **Changelog & Releases:** https://github.com/mcp-harness-labs/mcph/releases
- **GitHub Repository:** https://github.com/mcp-harness-labs/mcph
