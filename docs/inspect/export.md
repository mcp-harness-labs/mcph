# Schema Export & Snapshots

`mcph server inspect` can export raw tool parameter JSON Schemas, machine-readable snapshot artifacts, and compare snapshots offline with `mcph server diff`.

---

## Exporting tool input schemas (`--schema`)

To extract raw tool JSON Schemas for documentation, validation, or piping to `jq`:

```bash
mcph server inspect orders --schema | jq .
```

```json
{
  "get_order": {
    "type": "object",
    "properties": {
      "order_id": {
        "type": "string",
        "description": "The unique UUID of the order."
      }
    },
    "required": [
      "order_id"
    ]
  }
}
```

---

## Exporting full inspection metadata (`--json`)

To export complete server metadata, protocol identity, token statistics, and full schemas:

```bash
mcph server inspect orders --json
```

```json
{
  "schema_version": 1,
  "server": "orders",
  "transport": "stdio",
  "server_name": "orders-server",
  "server_version": "1.0.0",
  "protocol_version": "2024-11-05",
  "startup_seconds": 0.085,
  "tools_count": 3,
  "tools_tokens": 940,
  "stats": {
    "chars": 3572,
    "words": 412,
    "tokens": 940,
    "tokens_min": 893,
    "tokens_max": 1021
  },
  "tools": [
    {
      "name": "get_order",
      "description": "Fetch order details by order_id.",
      "title": null,
      "estimated_tokens": 220,
      "stats": {
        "chars": 832,
        "words": 92,
        "tokens": 220,
        "tokens_min": 208,
        "tokens_max": 238
      },
      "annotations": {
        "read_only_hint": true,
        "destructive_hint": null,
        "idempotent_hint": null,
        "open_world_hint": null
      },
      "input_schema": {
        "type": "object",
        "properties": {
          "order_id": {"type": "string", "description": "The unique UUID of the order."}
        },
        "required": ["order_id"]
      },
      "output_schema": null
    }
  ]
}
```

The exported snapshot follows the versioned schema [`inspect-snapshot.schema.json`](https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-snapshot.schema.json).

---

## Comparing server snapshots (`mcph server diff`)

To track how server definitions, schemas, and token weights change across versions or git branches, compare two exported JSON snapshots:

```bash
# Export snapshots at two points in time
mcph server inspect orders --json > base.json
# ... make schema/tool changes ...
mcph server inspect orders --json > head.json

# Compare snapshots offline without running the server
mcph server diff base.json head.json
```

```text
Base: base.json (orders, version 1.0.0, stdio, 3 tools, ~940 estimated tokens)
Head: head.json (orders, version 1.1.0, stdio, 4 tools, ~1,120 estimated tokens)

Summary: 1 added, 0 removed, 1 modified, 2 unchanged; estimated definition tokens: +180 (+19.1%)

Added tools (1):
  + export_orders (~120 tokens) [read-only]
      Export order history as CSV or JSON.

Modified tools (1):
  ~ list_orders (~370 tokens, Δ +60)
      Description: Search orders with filtering. -> Search orders with filtering and sorting.
      Input schema:
        + added parameter `sort_by` (string, optional)

Unchanged tools (2):
  get_order, cancel_order
```

### Diff contract & behavior

- **Tool matching:** Tools are matched by their client-visible name.
- **Schema normalization:** JSON Schema dictionary keys are normalized recursively, preventing false diffs caused solely by key reordering.
- **Detailed changes:** Diffs highlight description/title updates, added/removed/modified parameters, required property changes, output schema additions/removals, and behavioral annotation hints (`[read-only]`, `[destructive]`, `[idempotent]`, `[open-world]`).
- **Token deltas:** Measures per-tool and total server estimated definition-token weight deltas.
- **Exit codes:** Exits with `0` when snapshots are successfully compared (regardless of whether changes exist), and `2` if a snapshot file is missing, unreadable, not JSON, or of an unsupported schema version.

---

## Next

- [Inspector](inspector.md): Interactive schema inspection and tool parameter details.
- [Profiler](profiler.md): Analyze token weight rankings, schema bloat, and context budgeting.
- [Running Doctor](../checks/doctor.md): Run automated pre-flight checks and lint rules.
