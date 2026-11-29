"""Servidor MCP da Pluggy (Streamable HTTP): documentação de Open Finance brasileiro.

Usado sem autenticação, apenas com as ferramentas públicas de documentação
(ver `PLUGGY_ALLOWED_TOOLS`). As ferramentas que fazem chamadas reais à API Pluggy
e as do portal do desenvolvedor ficam bloqueadas pela allowlist.
"""

from __future__ import annotations

from config.settings import PLUGGY_ALLOWED_TOOLS, Settings
from mcp_layer.client_manager import MCPClientManager, ServerSpec

SERVER_NAME = "pluggy"


def build_spec(settings: Settings) -> ServerSpec:
    return ServerSpec(
        name=SERVER_NAME,
        label="Pluggy MCP (documentação)",
        transport="streamable-http",
        target=settings.pluggy_mcp_url,
        allowed_tools=PLUGGY_ALLOWED_TOOLS,
    )


def search_docs(manager: MCPClientManager, query: str, limit: int = 5) -> str:
    """Busca na documentação da Pluggy (texto devolvido pelo servidor)."""
    return manager.call_tool(SERVER_NAME, "search_docs", {"query": query, "limit": limit}).text
