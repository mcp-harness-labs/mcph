"""Thin adapter over the FastMCP client.

mcph talks to MCP servers only through this module, so FastMCP's types and API
changes stay contained here.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import (
    ClientTransport,
    StdioTransport,
    StreamableHttpTransport,
)
from mcp import types as mcp_types
from mcp.shared.exceptions import MCPError

from mcph.auth_probe import AuthInfo, probe_auth
from mcph.config import (
    BearerAuthConfig,
    ClientCredentialsAuthConfig,
    HttpServerConfig,
    OAuthAuthConfig,
    ServerConfig,
    StdioServerConfig,
)
from mcph.direct_target import DirectHttpServer, login_command
from mcph.environment import EnvError, expand, reference_variables, server_environment, variables
from mcph.oauth_m2m import get_client_credentials, obtain_token_with_client_credentials
from mcph.oauth_refresh import REFRESH_MARGIN_SECONDS, RefreshError, refresh
from mcph.token_store import StoredToken, TokenStore, TokenStoreError
from mcph.tokens import estimate_tool_tokens

DEFAULT_TIMEOUT_SECONDS = 30.0

_STDERR_TAIL_LINES = 10

# A bearer token is visible ASCII without spaces (RFC 6750 allows more, but not
# whitespace or control characters, which would also corrupt the header).
_TOKEN = re.compile(r"[\x21-\x7e]+")


@dataclass(frozen=True)
class ToolAnnotations:
    """What a server says about how a tool behaves.

    A field is ``None`` when the server did not say. The hints are the server's
    own claims, not something mcph has verified.
    """

    title: str | None = None
    read_only_hint: bool | None = None
    destructive_hint: bool | None = None
    idempotent_hint: bool | None = None
    open_world_hint: bool | None = None


@dataclass(frozen=True)
class ToolInfo:
    """A tool exposed by an MCP server, as the server described it.

    The schemas are the dicts the server sent. Rules read the same objects, so
    they must not change them.
    """

    name: str
    description: str | None = None
    title: str | None = None
    input_schema: dict[str, Any] = field(default_factory=dict)
    """The JSON Schema of the tool's arguments."""
    output_schema: dict[str, Any] | None = None
    """The JSON Schema of the tool's result, if the server declares one."""
    annotations: ToolAnnotations = field(default_factory=ToolAnnotations)
    estimated_tokens: int = 0
    """Estimated token weight of the tool definition when serialized for an LLM."""

    def __post_init__(self) -> None:
        if not self.estimated_tokens and (self.name or self.description or self.input_schema):
            object.__setattr__(
                self,
                "estimated_tokens",
                estimate_tool_tokens(self.name, self.description, self.input_schema),
            )


@dataclass(frozen=True)
class ServerSnapshot:
    """What mcph learned by connecting to a server and talking MCP to it.

    ``startup_seconds`` is the time until the connection was ready: starting the
    process and the handshake for a stdio server, the handshake alone for an
    HTTP server (which is already running).
    """

    server_name: str | None
    server_version: str | None
    protocol_version: str | None
    startup_seconds: float
    tools: tuple[ToolInfo, ...]
    transport: str = "stdio"
    tools_tokens: int = 0
    """Estimated total tokens consumed by all tools on this server."""

    def __post_init__(self) -> None:
        if not self.tools_tokens and self.tools:
            object.__setattr__(
                self,
                "tools_tokens",
                sum(t.estimated_tokens for t in self.tools),
            )


class ServerError(Exception):
    """A server could not be reached, did not answer, or failed to list tools."""

    def __init__(
        self,
        message: str,
        stderr_tail: str = "",
        *,
        auth: AuthInfo | None = None,
        timed_out: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.stderr_tail = stderr_tail
        self.auth = auth
        """What the server says about the auth it needs: set when it answered 401, and
        when an OAuth server has no usable login yet and was asked what it needs."""
        self.timed_out = timed_out


async def snapshot_server(
    server: ServerConfig,
    *,
    cwd: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ServerSnapshot:
    """Check a server of either transport; ``cwd`` is where stdio servers run."""
    if isinstance(server, HttpServerConfig):
        return await snapshot_http_server(server, timeout=timeout, base_dir=cwd)
    return await snapshot_stdio_server(server, cwd=cwd, timeout=timeout)


async def snapshot_stdio_server(
    server: StdioServerConfig,
    *,
    cwd: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ServerSnapshot:
    """Start a stdio server, complete the MCP handshake, list its tools, stop it.

    The server runs in ``cwd`` with a minimal inherited environment (HOME, PATH
    and a few other basics) plus the variables of the server's ``env_file`` and
    ``env`` (see :mod:`mcph.environment`); the rest of the caller's environment is
    deliberately not passed on. Whatever happens, the server process is stopped
    before this returns.

    Raises :class:`ServerError` if the environment cannot be put together (a file
    is missing, a variable is not set), the server cannot be started, does not
    answer within ``timeout`` seconds, or fails while being queried. The server's
    stderr output is attached to the error to explain why.
    """
    async with _connect_stdio(server, cwd=cwd, timeout=timeout) as session:
        return await session.snapshot()


@asynccontextmanager
async def _connect_stdio(
    server: StdioServerConfig, *, cwd: Path, timeout: float
) -> AsyncIterator[ServerSession]:
    try:
        env = server_environment(server, cwd)
    except EnvError as exc:
        raise ServerError(str(exc)) from exc
    with tempfile.TemporaryDirectory(prefix="mcph-") as tmp:
        stderr_path = Path(tmp) / "stderr.log"
        transport = StdioTransport(
            command=server.command,
            args=server.args,
            env=env or None,
            cwd=str(cwd),
            keep_alive=False,  # stop the process when the client disconnects
            log_file=stderr_path,
        )
        async with _connect_transport(
            transport,
            kind="stdio",
            connecting="starting the server",
            timeout=timeout,
            stderr_path=stderr_path,
        ) as session:
            yield session


async def snapshot_http_server(
    server: HttpServerConfig,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    store: TokenStore | None = None,
    base_dir: Path | None = None,
) -> ServerSnapshot:
    """Connect to a Streamable HTTP server, handshake and list its tools.

    If the server has a ``command``, mcph starts it as a subprocess and stops it
    when the check is done. If the server has ``auth``, a bearer token is sent with
    every request: read from the environment variable the config names (or, if that
    is not set, from the ``env_file`` of the server, which is relative to ``base_dir``,
    the directory of ``mcph.yaml``), or, for ``type: oauth``, the token
    ``mcph server auth login`` stored in ``store`` (refreshed first if it has expired
    or is about to, when the login left a refresh token). It never appears in an error.
    Raises :class:`ServerError` if the token is missing or expired and cannot be
    refreshed, the server cannot be reached, does not answer within ``timeout``
    seconds, or fails while being queried; the message names the URL. If the
    server refuses us (401, or 403 for a missing scope), the error says why and
    carries what the server advertises (:attr:`ServerError.auth`).
    """
    async with _connect_http(server, timeout=timeout, store=store, base_dir=base_dir) as session:
        return await session.snapshot()


@asynccontextmanager
async def connect_server(
    server: ServerConfig, *, cwd: Path, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> AsyncIterator[ServerSession]:
    """Open an initialized session with the same transport and auth as inspection."""
    if isinstance(server, HttpServerConfig):
        async with _connect_http(server, timeout=timeout, base_dir=cwd) as session:
            yield session
    else:
        async with _connect_stdio(server, cwd=cwd, timeout=timeout) as session:
            yield session


@asynccontextmanager
async def _connect_http(
    server: HttpServerConfig, *, timeout: float, base_dir: Path | None, store: TokenStore | None = None
) -> AsyncIterator[ServerSession]:
    from mcph.server_process import managed_server_process

    async with managed_server_process(server, base_dir or Path.cwd(), timeout=timeout):
        try:
            token = await _resolve_token(server, store or TokenStore(), timeout, base_dir)
        except ServerError as error:
            if isinstance(server.auth, OAuthAuthConfig | ClientCredentialsAuthConfig):
                # Not logged in (or the login is unusable): ask the server what it needs,
                # so the report can say whether signing in could work at all.
                error.auth = await probe_auth(server.url, timeout=timeout)
            raise
        try:
            async with _connect_transport(
                StreamableHttpTransport(url=server.url, auth=token),
                kind="http",
                connecting=f"connecting to {server.url}",
                timeout=timeout,
                secrets=(token,) if token else (),
            ) as session:
                yield session
        except ServerError as error:
            if error.timed_out:
                raise
            auth = await probe_auth(server.url, timeout=timeout, token=token)
            if auth is None:
                raise
            raise ServerError(_auth_message(server, auth), auth=auth) from error


async def _resolve_token(
    server: HttpServerConfig,
    store: TokenStore,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    base_dir: Path | None = None,
) -> str | None:
    """The token to send to ``server``, or ``None`` if it has no ``auth``."""
    if isinstance(server.auth, OAuthAuthConfig | ClientCredentialsAuthConfig):
        return await read_stored_token(server, store, timeout, base_dir=base_dir)
    return _read_token(server, base_dir)


async def read_stored_token(
    server: HttpServerConfig,
    store: TokenStore,
    timeout: float,
    *,
    base_dir: Path | None = None,
) -> str:
    """The access token ``mcph server auth login`` stored, renewed first if need be.

    If the server has client credentials (or is in M2M mode), a missing or expired token
    is automatically acquired headlessly. For interactive OAuth without client credentials,
    an expired token is refreshed with its refresh token if available, else asks for login.
    Raises :class:`ServerError` with a message that says what to do. Shared with the proxy,
    which asks for the token again for every request.
    """
    try:
        creds = get_client_credentials(server, base_dir)
    except EnvError as exc:
        raise ServerError(str(exc)) from exc
    login = f"run `{login_command(server)}`"
    try:
        stored: StoredToken | None = await store.load(server)
    except TokenStoreError as exc:
        raise ServerError(f"{exc} ({login})") from exc

    if creds is not None:
        if stored is None or stored.expires_within(REFRESH_MARGIN_SECONDS):
            return (
                await obtain_token_with_client_credentials(
                    server, creds[0], creds[1], timeout=timeout, store=store
                )
            ).access_token
        return stored.access_token

    if stored is None:
        raise ServerError(f"not logged in ({login})")
    if stored.refreshable and stored.expires_within(REFRESH_MARGIN_SECONDS):
        try:
            return (await refresh(server, store, timeout=timeout)).access_token
        except RefreshError as exc:
            if stored.expired():
                raise ServerError(
                    f"the stored token {stored.describe()} "
                    f"and refreshing it failed: {exc} ({login})"
                ) from exc
    elif stored.expired():
        raise ServerError(f"the stored token {stored.describe()} ({login})")
    return stored.access_token


def _read_token(server: HttpServerConfig, base_dir: Path | None = None) -> str | None:
    """The bearer token of the server's ``auth.token``, or ``None`` if it has none.

    The variables it refers to come from the environment of this process and, if that does
    not have them, from the ``env_file`` of the server (relative to ``base_dir``, by default the
    current directory).
    """
    if not isinstance(server.auth, BearerAuthConfig):
        return None
    try:
        sources = reference_variables(server, base_dir or Path.cwd())
        value = expand(server.auth.token, sources, where="auth.token", files=server.env_file)
    except EnvError as exc:
        raise ServerError(str(exc)) from exc
    token = value.strip()
    names = _token_variables(server.auth)
    if not token:
        verb = "is" if "," not in names else "are"
        raise ServerError(f"auth.token is empty ({names} {verb} empty)")
    if not _TOKEN.fullmatch(token):
        raise ServerError(
            "auth.token does not hold a usable bearer token (spaces and control "
            f"characters are not allowed; check {names})"
        )
    return token


def _token_variables(auth: BearerAuthConfig) -> str:
    """The variables a bearer token is made of, for messages: ``$DOCS_TOKEN``."""
    return ", ".join(f"${name}" for name in variables(auth.token))


def _auth_message(server: HttpServerConfig, auth: AuthInfo) -> str:
    """Say in one line why the server refused us; the details come with ``auth``."""
    if server.auth is None:
        if isinstance(server, DirectHttpServer):
            return (
                f"authentication required: the server answered {auth.status} "
                f"(if it supports OAuth, run `{login_command(server)}`)"
            )
        return (
            f"authentication required: the server answered {auth.status} "
            "(add `auth` to this server in mcph.yaml)"
        )
    if isinstance(server.auth, OAuthAuthConfig | ClientCredentialsAuthConfig):
        again = f"run `{login_command(server)}` again"
        if auth.error == "insufficient_scope" and isinstance(server, DirectHttpServer):
            return "the stored token lacks a required scope (configure this endpoint and its OAuth scopes in mcph.yaml)"
        if auth.error == "insufficient_scope":
            return (
                "the stored token lacks a scope the server requires "
                f"(add it to `scopes`, then {again})"
            )
        return f"the server rejected the stored token (HTTP {auth.status}); {again}"
    names = _token_variables(server.auth)
    if auth.error == "insufficient_scope":
        return f"the token in {names} lacks a scope the server requires"
    return f"the server rejected the token in {names} (HTTP {auth.status})"


class ToolCallError(Exception):
    """No terminal MCP tool result was received (not a tool result with isError)."""


@dataclass(frozen=True)
class ToolReply:
    result: dict[str, Any]
    seconds: float


@dataclass(frozen=True)
class ServerSession:
    """An open MCP session; callers never depend on FastMCP types."""

    _client: Client
    _kind: str
    _startup_seconds: float
    _deadline: float
    _timeout: float
    _stderr_path: Path | None
    _secrets: Sequence[str]

    async def snapshot(self) -> ServerSnapshot:
        with _server_errors("listing tools", self._timeout, self._stderr_path, self._secrets):
            async with asyncio.timeout_at(self._deadline):
                tools = await self._client.list_tools()
        info = self._client.server_info
        return ServerSnapshot(
            server_name=info.name if info else None,
            server_version=info.version if info else None,
            protocol_version=self._client.protocol_version,
            startup_seconds=self._startup_seconds,
            tools=tuple(_tool_info(tool) for tool in tools),
            transport=self._kind,
        )

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolReply:
        """Send one tools/call, without schema discovery or automatic input/retries."""
        request = mcp_types.CallToolRequest(
            params=mcp_types.CallToolRequestParams(name=name, arguments=arguments)
        )
        try:
            async with asyncio.timeout(self._timeout):
                started = time.perf_counter()
                # call_tool_mcp may list tools after the reply to validate the advertised
                # output schema, or repeat a call to complete an input-required round trip.
                response = await self._client.session.send_request(request, mcp_types.CallToolResult)
                seconds = time.perf_counter() - started
            return ToolReply(response.model_dump(mode="json", by_alias=True, exclude_unset=True), seconds)
        except TimeoutError:
            raise ToolCallError(f"timed out after {self._timeout:g} s") from None
        except MCPError as exc:
            if exc.code == mcp_types.CONNECTION_CLOSED:
                raise ToolCallError("MCP connection closed") from None
            raise ToolCallError(f"MCP request error (code {exc.code})") from None
        except Exception as exc:
            # Server messages/validation details can contain inputs, output or secrets.
            raise ToolCallError(f"no usable MCP result ({type(exc).__name__})") from None


@asynccontextmanager
async def _connect_transport(
    transport: ClientTransport,
    *,
    kind: str,
    connecting: str,
    timeout: float,
    stderr_path: Path | None = None,
    secrets: Sequence[str] = (),
) -> AsyncIterator[ServerSession]:
    deadline = asyncio.get_running_loop().time() + timeout
    started = time.perf_counter()
    async with AsyncExitStack() as stack:
        with _server_errors(connecting, timeout, stderr_path, secrets):
            async with asyncio.timeout_at(deadline):
                client = await stack.enter_async_context(Client(transport))
        yield ServerSession(client, kind, time.perf_counter() - started, deadline, timeout, stderr_path, secrets)


@contextmanager
def _server_errors(
    phase: str, timeout: float, stderr_path: Path | None, secrets: Sequence[str]
) -> Iterator[None]:
    try:
        yield
    except TimeoutError:
        raise ServerError(
            f"timed out after {timeout:g} s while {phase}",
            _stderr_tail(stderr_path),
            timed_out=True,
        ) from None
    except Exception as exc:
        detail = _redact(str(exc) or type(exc).__name__, secrets)
        raise ServerError(
            f"failed while {phase}: {detail}", _stderr_tail(stderr_path)
        ) from exc


def _tool_info(tool: Any) -> ToolInfo:
    """Turn a tool as the MCP client returns it into mcph's own type."""
    annotations = tool.annotations
    return ToolInfo(
        name=tool.name,
        description=tool.description,
        title=tool.title,
        input_schema=dict(tool.input_schema or {}),
        output_schema=None if tool.output_schema is None else dict(tool.output_schema),
        annotations=ToolAnnotations()
        if annotations is None
        else ToolAnnotations(
            title=annotations.title,
            read_only_hint=annotations.read_only_hint,
            destructive_hint=annotations.destructive_hint,
            idempotent_hint=annotations.idempotent_hint,
            open_world_hint=annotations.open_world_hint,
        ),
    )


def _redact(text: str, secrets: Sequence[str]) -> str:
    """Hide secrets in text that comes from a library and may echo what we sent."""
    for secret in secrets:
        text = text.replace(secret, "***")
    return text


def _stderr_tail(path: Path | None) -> str:
    # The log file only exists once the stdio transport got as far as opening it.
    if path is None or not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return "\n".join(text.rstrip().splitlines()[-_STDERR_TAIL_LINES:])
