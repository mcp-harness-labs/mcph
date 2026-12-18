"""A Streamable HTTP target supplied directly on the command line."""

from hashlib import sha256
from shlex import quote
from urllib.parse import urlsplit

import httpx2

from mcph.config import ConfigError, HttpServerConfig, OAuthAuthConfig


class DirectHttpServer(HttpServerConfig):
    """An in-memory server entry, never loaded from mcph.yaml."""


def direct_http_server(value: str) -> DirectHttpServer | None:
    """Resolve a literal URL, or return None for a configured server name."""
    if ":" not in value and "/" not in value:
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ConfigError("Expected a valid http:// or https:// MCP endpoint URL.") from None
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or port == 0
        or "\\" in value
        or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ConfigError("Expected a valid http:// or https:// MCP endpoint URL.")
    # A URL may appear in diagnostics and traces. Do not accept credential-bearing
    # URLs; arbitrary query parameters can carry access tokens too.
    if "@" in parts.netloc or "?" in value or "#" in value:
        raise ConfigError("A direct MCP URL cannot contain user information, a query string, or a fragment.")
    try:
        httpx2.URL(value)
    except httpx2.InvalidURL:
        raise ConfigError("Expected a valid http:// or https:// MCP endpoint URL.") from None
    name = f"url-{sha256(value.encode()).hexdigest()[:12]}"
    return DirectHttpServer(name=name, transport="http", url=value, auth=OAuthAuthConfig())


def login_command(server: HttpServerConfig) -> str:
    """The login invocation to show in errors (without any credentials)."""
    target = server.url if isinstance(server, DirectHttpServer) else server.name
    return f"mcph server login {quote(target)}"
