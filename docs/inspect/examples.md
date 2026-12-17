# Direct Tool Examples

Use a tool example when you know the exact arguments and want to check the server's reply directly. This catches changes an inspection snapshot can miss, without running an agent, model, or judge.

## Define cases

The optional `examples` path on a server entry is relative to `mcph.yaml`. The configuration still controls transport, credentials, and the server process. You can use the same examples against different server entries.

```yaml title="mcph.yaml"
--8<-- "examples/inspector/mcph.yaml"
```

```yaml title="tool-examples.yaml"
--8<-- "examples/inspector/tool-examples.yaml"
```

Each case has a unique filename-safe `name`, a `tool`, and optional `arguments` (default `{}`). `check` requires an `expect` block for every case. If you omit `is_error` inside that block, the check expects success. Use `is_error: true` for an expected tool error; a missing reply or JSON-RPC error always fails the case.

Under `structured_content`, objects match by subset: extra fields at any matched object level are ignored. Arrays match in order and exactly, including any objects inside them. A missing field is not the same as a field set to `null`. For a text-only tool, you can check `expect: {is_error: false}` but this does not check the reply text.

## Check a server

```console
--8<-- "examples/inspector/outputs/8-example-check.txt"
```

Cases run in file order on one session. An assertion mismatch names the case and the failing field. The command exits nonzero on a mismatch or execution failure, so it can run in CI. `--file path/to/examples.yaml` overrides the configured file and works without an `examples` setting. With a direct Streamable HTTP URL, `--file` is required and no `mcph.yaml` is read:

```console
--8<-- "examples/inspector/outputs/11-url-check.txt"
```

## Capture replies

```bash
mcph server example capture orders --output-dir ./captured-examples
```

Capture runs the same calls but ignores assertions and permits cases without `expect`. It writes a JSON file per returned result, including tool errors, and reports execution failures separately. As with `check`, pass `--file tool-examples.yaml` when using a direct URL.

By default, if a capture already exists, the command stops before calling any tools. To refresh existing captures, add `--force`:

```bash
mcph server example capture orders --output-dir ./captured-examples --force
```

`--force` replaces same-named regular files, not symlinks or directories. If a call fails without returning a result, its existing capture stays in place.

For example, `get-shipped-order.json` contains the recorded `tools/call` request and MCP result:

```json
--8<-- "examples/inspector/outputs/9-example-capture.json"
```

Both commands run **real tools**, so use a test target if calls can change state. Captures contain the arguments and result as returned by the server, which can include sensitive data. Review them before sharing or committing them.

## Profile representative replies

[The inspector profiler](profiler.md#profiling-live-tool-responses) also uses this file, but runs only cases marked `profile: true` that expect success. Mark only calls that are safe to rerun. The profiler measures replies; it does not check assertions or create captures.
