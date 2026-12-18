# Inspector

`mcph server inspect` gives developers an interactive, immediate view of what an MCP server publishes to AI agents and clients—without running an LLM turn or agent session.

---

## Quick start

This page uses [`examples/inspector`](https://github.com/mcp-harness-labs/mcph/tree/main/examples/inspector). **Every output on this page is a file of that folder**, recorded from a real run by `record.sh`.

Inspect any configured server in `mcph.yaml`:

````console
$ mcph server inspect orders
--8<-- "examples/inspector/outputs/1-inspect.md"
````

Or inspect a running Streamable HTTP server by its full endpoint URL, without a `mcph.yaml`:

```bash
mcph server inspect "$MCP_URL"
mcph server inspect "$MCP_URL" --json > snapshot.json
```

A direct URL does not read project configuration. Don't include user information, a query string, or a fragment. If the endpoint advertises OAuth, [sign in by URL](../proxy/auth.md#sign-in-by-url) before inspecting.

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

The default output is Markdown: the server name is the top-level heading, followed by a bulleted summary and a section for each tool. To save the output, run `mcph server inspect orders > inspection.md`.

### Server header
- **`Server:`** The configured server name or direct URL.
- **`Transport:`** How the server was reached: `stdio`, `http`, or `gateway` for the aggregated view.
- **`Identity:`** The server name and version announced during handshake.
- **`Protocol:`** The negotiated MCP protocol specification version.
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
`### Tool Description (<tokens> tokens)` shows the description as sent by the server in a fenced code block, so any Markdown in the description is shown literally.

---

## Inspecting the gateway

When combining multiple servers behind `--gateway`, inspect the aggregated gateway view by passing `gateway`:

```bash
mcph server inspect gateway
```

The gateway view applies prefixing (`<server>_<tool>`) to prevent tool collisions and computes the cumulative token footprint across all connected backends.

---

## Next

- [Profiler](profiler.md): Analyze definition footprints and measure live replies from selected examples.
- [Direct Tool Examples](examples.md): Check or capture what a tool returns for exact arguments.
- [Schema Export & Snapshots](export.md): Export raw parameter schemas, full inspection JSON artifacts, and compare snapshots with `mcph server diff`.
- [Diagnostic Checks](../doctor/checks.md): Run automated pre-flight checks and lint rules.
