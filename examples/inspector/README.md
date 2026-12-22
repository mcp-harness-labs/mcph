# Inspector & Server Diff Example

Demonstrates interactive tool inspection, definition and response profiling, direct tool example checks and captures, schema and snapshot export, and offline snapshot comparison with `mcph server diff`.

## Files

- `server.py`: Base MCP server (version 1.0.0) exposing three tools with behavioral annotations (`get_order`, `list_orders`, `cancel_order`). Runs over stdio by default, or Streamable HTTP on loopback port 8090 with `--http`.
- `server_v2.py`: Evolved MCP server (version 1.1.0) with updated descriptions, an added `status` parameter on `list_orders`, an `idempotent` annotation on `cancel_order`, and a newly added `export_orders` tool.
- `mcph.yaml`: Configures the base `orders` server and references `tool-examples.yaml`.
- `mcph-v2.yaml`: Configures the evolved `orders` server.
- `tool-examples.yaml`: Two reusable read-only requests, one marked for live profiling.
- `record.sh`: Records outputs of each command into `outputs/`.

## Try it

### 1. Interactive inspection

```bash
mcph server inspect orders
```

The [recorded default output](outputs/1-inspect.md) is Markdown. Tool descriptions are in code fences so their contents are displayed literally.

### 2. Token footprint profiling

```bash
mcph server inspect orders --profile
```

This profiles definitions and runs the `get-shipped-order` case for its response profile. Plain inspection and the JSON and schema exports do not call tools.

```bash
mcph server inspect orders --metrics --profile > metrics.txt
```

The [recorded metrics](outputs/12-inspect-metrics.txt) show the server-wide totals first, followed by each tool's definition tokens and any profiled reply tokens. Omit `--profile` to export definition metrics without calling tools.

### 3. Check and capture tool examples

```bash
mcph server example check orders
mcph server example capture orders --output-dir ./captured-examples
```

Both commands run all cases. Capture writes raw MCP result fields and refuses existing files by default. Use a fresh output directory or add `--force` to refresh existing captures.

### 4. Schema and snapshot export

```bash
mcph server inspect orders --schema
mcph server inspect orders --json > outputs/4-inspect-snapshot-v1.json
mcph -c mcph-v2.yaml server inspect orders --json > outputs/5-inspect-snapshot-v2.json
```

### 5. Comparing snapshots

```bash
# Human-readable diff; exits with status 1 because these tool definitions differ
mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --strict

# Machine-readable JSON diff
mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --json
```

### 6. Use a direct URL

Start the same server with `python server.py --http`. In another terminal, use an empty directory and copy only `tool-examples.yaml` into it:

```bash
mcph server inspect http://127.0.0.1:8090/mcp --profile --examples-file tool-examples.yaml
mcph server example check http://127.0.0.1:8090/mcp --file tool-examples.yaml
```

Run `./record.sh --direct-only` to start the server and record just these two commands automatically. Stop a manually started example server before recording, so port 8090 is free.
