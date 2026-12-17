$ mcph eval report diff base.json head.json --markdown
### mcph eval report diff: 1 regression

Base `base.json` (mcph 0.9.2, made 2026-12-17 07:26 UTC), head `head.json` (mcph 0.9.2, made 2026-12-17 07:26 UTC).

Compared 1 task in cells: 1 regression, 0 improvements, 0 other changes, 0 unchanged.

#### Regressions (1)

Tasks in cells that passed in the base and do not pass in the head.

| Suite | Task | Cell | Base | Head |
|---|---|---|---|---|
| runtime | lookup-order | recorded/orders | OK | **0/2 FAIL** |

- `runtime` / `lookup-order` / `recorded/orders`: `no_tool_errors` failed in 2 of 2 runs (0 of 1 before): `seq 7 get_order {}: tool error: Error executing tool get_order: 1 validation error for get_orderArguments order…`
- `runtime` / `lookup-order` / `recorded/orders`: `args_match_schema` failed in 2 of 2 runs (0 of 1 before): `seq 7 get_order {}: 'order_id' is a required property`
- `runtime` / `lookup-order` / `recorded/orders`: `no_unknown_tools` failed in 2 of 2 runs (0 of 1 before): `seq 9 nope {}: the client had not been offered this tool`

#### Runtime measurements (per-run averages; informational)

Coverage is runs with a recorded value / total runs.

`runtime` / `lookup-order` / `recorded/orders`

| Metric | Base | Head | Change |
|---|---|---|---|
| MCP peak definitions (estimated serialized bytes) | 1,085 (1/1) | 1,085 (2/2) | 0 |
| MCP peak definitions (heuristic tokens, not billed) | 312 (1/1) | 312 (2/2) | 0 |
| MCP replies (original frame bytes) | 544 (1/1) | 909 (2/2) | +365 |
| Agent reported input tokens | unknown (0/1) | unknown (0/2) | no delta: base and head: replay: original agent usage and spend unknown |
| Agent reported cached input tokens | unknown (0/1) | unknown (0/2) | no delta: base and head: replay: original agent usage and spend unknown |
| Agent reported output tokens | unknown (0/1) | unknown (0/2) | no delta: base and head: replay: original agent usage and spend unknown |
| Agent USD cost | unknown (0/1) | unknown (0/2) | no delta: base and head: replay: original agent usage and spend unknown |
