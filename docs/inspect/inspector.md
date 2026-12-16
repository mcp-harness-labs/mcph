# Inspector

`mcph server inspect` gives developers an interactive, immediate view of what an MCP server publishes to AI agents and clients—without running an LLM turn or agent session.

---

## Quick start

Inspect any configured server in `mcph.yaml`:

```console
$ mcph server inspect orders
Server:   orders (stdio)
Identity: orders-server 1.0.0
Protocol: MCP 2024-11-05
Startup:  85 ms
Tools:    3 tools, 940 estimated tokens

## get_order (220 tokens) [read-only]
### Parameters (180 tokens)
  - order_id (string, required): The unique UUID of the order.
### Tool Description (40 tokens)
Fetch order details by order_id.

## list_orders (310 tokens) [read-only]
### Parameters (260 tokens)
  - customer_id (string, optional): Filter by customer ID.
  - status (enum: pending, shipped, cancelled, optional)
  - limit (integer, optional, default: 20)
### Tool Description (50 tokens)
Search orders with filtering and pagination.

## cancel_order (410 tokens) [destructive]
### Parameters (360 tokens)
  - order_id (string, required): The UUID of the order to cancel.
### Tool Description (50 tokens)
Cancel a pending order.
```

---

## How it works

When you run `mcph server inspect <server>`:

1. **Starts or connects:** Launches the `stdio` server process (with its configured environment and `env_file`) or connects to the `http` server (using stored credentials or bearer tokens).
2. **Performs MCP Handshake:** Negotiates the protocol version (e.g. `2024-11-05`) and captures startup latency in milliseconds.
3. **Queries Tools:** Calls `tools/list` to retrieve all exposed tool definitions.
4. **Calculates Token Footprints:** Measures the token weight of each tool definition, parameter schema, and description.
5. **Parses Parameter Details:** Extracts property types, required status, enum constraints, default values, and docstrings.
6. **Graceful Teardown:** Terminates the `stdio` process or closes the HTTP session.

---

## Output breakdown

### Server header
- **`Server:`** The configured server name and transport (`stdio` or `http`).
- **`Identity:`** The server name and version announced during handshake.
- **`Protocol:`** The negotiated MCP protocol specification version.
- **`Startup:`** Time taken to start the process and complete the handshake.
- **`Tools:`** Total number of exposed tools and cumulative estimated token footprint.

### Tool headers
Each tool begins with:
```
## <tool_name> (<tokens> tokens) [<annotations>]
```

Annotations highlight behavioral hints provided by the server:
- `[read-only]`: Declared with `read_only_hint: true`.
- `[destructive]`: Declared with `destructive_hint: true`.
- `[idempotent]`: Declared with `idempotent_hint: true`.
- `[open-world]`: Declared with `open_world_hint: true`.

### Parameters sub-section
`### Parameters (<tokens> tokens)` lists each input parameter:
```
  - <name> (<type>, <required|optional>[, enum: ...][, default: ...]): <description>
```

### Tool description sub-section
`### Tool Description (<tokens> tokens)` displays the human-readable explanation provided to the model.

---

## Inspecting the gateway

When combining multiple servers behind `--gateway`, inspect the aggregated gateway view by passing `gateway`:

```console
$ mcph server inspect gateway
Server:   gateway (gateway)
Protocol: MCP 2024-11-05
Startup:  120 ms
Tools:    7 tools, 2180 estimated tokens

## orders_get_order (220 tokens) [read-only]
### Parameters (180 tokens)
  - order_id (string, required): The unique UUID of the order.
### Tool Description (40 tokens)
Fetch order details by order_id.

## billing_get_invoice (340 tokens) [read-only]
...
```

The gateway view applies prefixing (`<server>_<tool>`) to prevent tool collisions and computes the cumulative token footprint across all connected backends.

---

## Next

- [Profiler](profiler.md): Analyze token weight rankings, schema bloat, and context budgeting.
- [Schema Export & Snapshots](export.md): Export raw parameter schemas, full inspection JSON artifacts, and compare snapshots with `mcph server diff`.
- [Running Doctor](../checks/doctor.md): Run automated pre-flight checks and lint rules.
