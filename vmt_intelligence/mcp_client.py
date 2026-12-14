"""Governed outbound MCP client for approved remote MCP servers."""
from __future__ import annotations

from contextlib import AsyncExitStack
from typing import Any
from urllib.parse import urlsplit


class MCPRemoteClient:
    """Connect to one configured MCP server over Streamable HTTP or STDIO.

    Supply a bearer token only for a server whose token has already been issued
    by its trusted authorization server. This class does not mint credentials.
    """

    def __init__(
        self,
        target: str | Any,
        *,
        bearer_token: str | None = None,
        timeout_seconds: float = 30.0,
    ):
        if isinstance(target, str):
            parsed = urlsplit(target)
            loopback = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            if (parsed.scheme != "https" and not (parsed.scheme == "http" and loopback)
                    or not parsed.hostname or parsed.username or parsed.password or parsed.fragment):
                raise ValueError("Remote MCP URLs must use HTTPS; HTTP is allowed only for loopback, without embedded credentials or fragments.")
        if timeout_seconds < 1 or timeout_seconds > 300:
            raise ValueError("MCP timeout must be between 1 and 300 seconds.")
        self.target = target
        self.bearer_token = bearer_token
        self.timeout_seconds = timeout_seconds
        import os
        self.egress_proxy = os.getenv("VMT_MCP_EGRESS_PROXY", "").strip() or None
        self.require_egress_proxy = os.getenv("VMT_MCP_EGRESS_REQUIRE_PROXY", "0").strip() == "1"
        if self.require_egress_proxy and not self.egress_proxy:
            raise PermissionError("Institutional MCP egress proxy is required but not configured.")
        if self.egress_proxy:
            proxy_url = urlsplit(self.egress_proxy)
            if proxy_url.scheme != "https" or not proxy_url.hostname or proxy_url.username or proxy_url.password:
                raise ValueError("MCP egress proxy must be an HTTPS URL without embedded credentials.")
        self._stack = AsyncExitStack()
        self._client = None

    async def __aenter__(self):
        try:
            from mcp import Client
        except ImportError as exc:
            raise RuntimeError("Install requirements-mcp.txt to enable MCP client support.") from exc

        if isinstance(self.target, str):
            try:
                import httpx2
                from mcp.client.streamable_http import streamable_http_client
            except ImportError as exc:
                raise RuntimeError("The installed MCP SDK is missing its Streamable HTTP dependencies.") from exc
            headers = {"Authorization": f"Bearer {self.bearer_token}"} if self.bearer_token else {}
            http_client = httpx2.AsyncClient(
                headers=headers,
                timeout=httpx2.Timeout(self.timeout_seconds, read=max(self.timeout_seconds, 60.0)),
                follow_redirects=False,
                **({"proxy": self.egress_proxy} if self.egress_proxy else {}),
            )
            await self._stack.enter_async_context(http_client)
            transport = streamable_http_client(self.target, http_client=http_client)
            self._client = await self._stack.enter_async_context(Client(transport))
        else:
            self._client = await self._stack.enter_async_context(Client(self.target))
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        self._client = None
        return await self._stack.__aexit__(exc_type, exc, traceback)

    def _connected(self):
        if self._client is None:
            raise RuntimeError("Use MCPRemoteClient inside an async with block.")
        return self._client

    async def discover(self) -> dict:
        """Discover the remote server's tools, resources, and prompts."""
        client = self._connected()
        tool_result = await client.list_tools()
        resource_result = await client.list_resources()
        prompt_result = await client.list_prompts()
        return {
            "server_info": getattr(client, "server_info", None),
            "protocol_version": getattr(client, "protocol_version", None),
            "tools": getattr(tool_result, "tools", tool_result),
            "resources": getattr(resource_result, "resources", resource_result),
            "prompts": getattr(prompt_result, "prompts", prompt_result),
        }

    async def call_tool(self, name: str, arguments: dict | None = None):
        """Call one explicitly selected remote tool; callers retain approval policy."""
        if not name or len(name) > 128:
            raise ValueError("A valid MCP tool name is required.")
        return await self._connected().call_tool(name, arguments or {})

    async def read_resource(self, uri: str):
        """Read one explicitly selected remote resource."""
        if not uri or len(uri) > 2048:
            raise ValueError("A valid MCP resource URI is required.")
        return await self._connected().read_resource(uri)

    async def get_prompt(self, name: str, arguments: dict | None = None):
        """Render one explicitly selected remote prompt."""
        if not name or len(name) > 128:
            raise ValueError("A valid MCP prompt name is required.")
        return await self._connected().get_prompt(name, arguments or {})
