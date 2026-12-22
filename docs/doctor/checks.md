# Diagnostic Checks

`mcph doctor run` checks that your configured MCP servers start or connect, complete the MCP handshake and satisfy the diagnostic rules of the packs in `extends`. Use it during development or as a CI gate after [inspecting your server](../inspect/inspector.md). For the broader sequence from inspection through client testing and evals, see [Developer Workflow](../getting-started/workflow.md).

## Commands

| Command | Purpose |
|---|---|
| `mcph doctor run` | Checks connectivity, the handshake and pack diagnostic rules. |
| `mcph doctor run --target orders` | Runs the checks on just the `orders` server. |
| `mcph doctor run --profile` | Also displays tool token footprint breakdowns (see [Profile](profile.md)). |
| `mcph doctor run --strict` | Treats warnings as failures (exit code `1`) for CI. |
| `mcph doctor run --json` | [Exports a versioned diagnostics report](export.md#save-a-json-report) on stdout. |
| `mcph doctor diff BASE HEAD` | [Compares two saved diagnostics reports](export.md#compare-two-reports) offline. |
| `mcph doctor rules` | Lists loaded rules and their active severities without starting a server (see [Rules](rules.md)). |

## Selecting servers

By default, `doctor run` checks every configured server. Use `--target NAME` to check one, a comma-separated list to check several, or repeat the option. Names come from `mcph.yaml` or the file passed with `-c`. The run uses config order and checks each selected server once. Unknown names cause an error before any server is started or contacted.

Here is a run from the [`acme-pack` example](https://github.com/mcp-harness-labs/mcph/tree/main/examples/acme-pack). Its config contains both `orders` and `partner`, but this run checks only `orders`:

```console
--8<-- "examples/acme-pack/outputs/10-doctor-target.txt"
```

## How it works

For each selected server, `doctor`:

1. **Starts or connects:** Launches a `stdio` or command-backed `http` server, or connects to an already running `http` server.
2. **Completes MCP Handshake:** Notes the server name, version, and negotiated MCP protocol version.
3. **Queries Tools:** Calls `tools/list` to retrieve tool definitions (calling no tools).
4. **Evaluates Rules:** Runs the diagnostic rules provided by the packs listed under `extends` (see [Rules](rules.md)).
5. **Probes Authentication:** If an HTTP server rejects the connection, inspects the OAuth 2.1 challenge and protected resource metadata (see [Authentication & OAuth](auth.md)).

Each server gets `--timeout` seconds (default: 30s) to start and answer. A failure on one server does not block remaining servers from being checked.

---

## Reading the output

Here is the [`orders-server`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/orders-server) example output, which has three tools and one naming issue:

```console
--8<-- "examples/orders-server/outputs/3-doctor-run.txt"
```

The first line under the server displays startup transport, latency in milliseconds, server identity, protocol version, and total tool count. Subsequent lines report rule evaluations:

| Marker | Meaning |
|---|---|
| `OK` | The rule ran and found no violations. |
| `WARN` | The rule found a problem (does not fail the run unless `--strict` is enabled). |
| `ERROR` | The rule found a fatal issue, or the server could not be reached. Fails the run. |
| `OFF` | The rule is explicitly disabled in `mcph.yaml`. |
| `SKIP` | The rule could not run or was not applicable (skipped rules with the same reason share a line). |

The summary line reports overall health: `All servers OK`, warning counts if present, or `1 of 2 servers failed`.

---

## Exit codes

| Exit code | When |
|---|---|
| `0` | Every checked server is OK (warnings permitted). |
| `1` | A checked server failed, or, with `--strict`, warnings were reported. |
| `2` | The config is invalid or missing, the target selection is invalid, or an unknown option was supplied. |

Use `--strict` in CI pipelines so that any warning fails the build:

```bash
mcph doctor run --strict
```

---

## Timeouts and start failures

`--timeout SECONDS` limits how long each server may take to start and respond:

```console
--8<-- "examples/orders-server/outputs/5-doctor-run-timeout.txt"
```

When a `stdio` server fails to start or exits prematurely, `doctor` captures and displays its standard error tail to assist in debugging:

```console
orders
  ERROR  failed while starting uv: No such file or directory
         server stderr:
           error: command not found
```

---

## Next

- [Profile](profile.md): Measure and display tool token footprint breakdowns.
- [Rules](rules.md): Configuring rule severities in `mcph.yaml`.
- [Authentication & OAuth](auth.md): Auditing OAuth 2.1 metadata and token status.
