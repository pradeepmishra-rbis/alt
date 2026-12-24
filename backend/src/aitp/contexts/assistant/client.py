"""How agents reach tools: through the MCP server in normal use, directly in unit tests."""

import asyncio
from typing import Any, Protocol

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from aitp.config import get_settings
from aitp.contexts.assistant import tools
from aitp.platform.errors import DomainError
from aitp.platform.security import Principal


class ToolClient(Protocol):
    principal: Principal
    log: list[dict]

    def call(self, name: str, **arguments: Any) -> dict: ...


class DirectTools:
    def __init__(self, principal: Principal):
        self.principal = principal
        self.log: list[dict] = []

    def call(self, name: str, **arguments: Any) -> dict:
        self.log.append({"tool": name, "arguments": {k: str(v) for k, v in arguments.items()}, "via": "direct"})
        return tools.call_tool(self.principal, name, arguments)


class McpTools:
    """Passes on the user's own token, so the assistant can never see more than the user can."""

    def __init__(self, principal: Principal):
        self.principal = principal
        self.log: list[dict] = []

    def call(self, name: str, **arguments: Any) -> dict:
        self.log.append({"tool": name, "arguments": {k: str(v) for k, v in arguments.items()}, "via": "mcp"})
        return asyncio.run(self._call(name, {k: v for k, v in arguments.items() if v is not None}))

    async def _call(self, name: str, arguments: dict[str, Any]) -> dict:
        headers = {"authorization": f"Bearer {self.principal.token}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=20) as http,
            Client(streamable_http_client(get_settings().mcp_url, http_client=http)) as client,
        ):
            result = await client.call_tool(
                name, {k: str(v) if not isinstance(v, list) else v for k, v in arguments.items()}
            )
        if result.is_error:
            text = " ".join(getattr(c, "text", "") for c in result.content)
            raise DomainError(text[:300] or "The tool refused the request", code="tool_refused")
        return result.structured_content or {}
