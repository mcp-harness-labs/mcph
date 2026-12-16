# Inspector & Server Diff Example

Demonstrates interactive tool inspection, token weight profiling, schema and snapshot export, and offline snapshot comparison with `mcph server diff`.

## Files

- `server.py`: Base MCP server (version 1.0.0) exposing three tools with behavioral annotations (`get_order`, `list_orders`, `cancel_order`).
- `server_v2.py`: Evolved MCP server (version 1.1.0) with updated descriptions, an added `status` parameter on `list_orders`, an `idempotent` annotation on `cancel_order`, and a newly added `export_orders` tool.
- `mcph.yaml`: Configures the base `orders` server.
- `mcph-v2.yaml`: Configures the evolved `orders` server.
- `record.sh`: Records outputs of each command into `outputs/`.

## Try it

### 1. Interactive inspection

```bash
mcph server inspect orders
```

### 2. Token footprint profiling

```bash
mcph server inspect orders --profile
```

### 3. Schema and snapshot export

```bash
mcph server inspect orders --schema
mcph server inspect orders --json > outputs/4-inspect-snapshot-v1.json
mcph -c mcph-v2.yaml server inspect orders --json > outputs/5-inspect-snapshot-v2.json
```

### 4. Comparing snapshots

```bash
# Human-readable diff
mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json

# Machine-readable JSON diff
mcph server diff outputs/4-inspect-snapshot-v1.json outputs/5-inspect-snapshot-v2.json --json
```
