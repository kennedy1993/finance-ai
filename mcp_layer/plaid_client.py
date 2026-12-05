"""Servidor MCP oficial da Plaid (`mcp-server-plaid`, STDIO).

Papel no sistema: criar o Item Sandbox (`get_sandbox_access_token`) e pesquisar a
documentação da Plaid. Ele não consulta contas/transações — isso é do `finance-data`.

Por que `uvx` com `mcp<2`: o pacote 0.1.0 foi escrito para o MCP SDK 1.x e quebra no
2.x (`'Server' object has no attribute 'list_tools'`). O `uvx` cria um ambiente
isolado só para ele, sem afetar o SDK 2.x usado pelo app.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass

from mcp.client.stdio import StdioServerParameters

from config.settings import PLAID_OFFICIAL_ALLOWED_TOOLS, Settings
from mcp_layer.client_manager import MCPClientManager, MCPError, ServerSpec

SERVER_NAME = "plaid"
PLAID_MCP_PACKAGE = "mcp-server-plaid==0.1.0"
PLAID_MCP_SDK_CONSTRAINT = "mcp>=1.9,<2"
# O pacote declara `plaid-python` sem versão; a 48.0.0 (03/12/2026) removeu `plaid.api` e
# quebrou o servidor. Fixamos a mesma versão do uv.lock (um teste garante que coincidam).
PLAID_SDK_PIN = "plaid-python==47.0.0"
# Argumentos do uvx — o Dockerfile pré-instala exatamente o mesmo ambiente.
UVX_ARGS = [
    "--quiet",
    "--with",
    PLAID_MCP_SDK_CONSTRAINT,
    "--with",
    PLAID_SDK_PIN,
    PLAID_MCP_PACKAGE,
]

_TOKEN_RE = re.compile(r"Access Token:\s*(\S+)")
_ITEM_RE = re.compile(r"Item ID:\s*(\S+)")


@dataclass(frozen=True)
class SandboxItem:
    access_token: str
    item_id: str

    def __repr__(self) -> str:  # nunca exibir o token em logs/tracebacks
        return f"SandboxItem(item_id={self.item_id!r}, access_token='***')"


def build_spec(settings: Settings) -> ServerSpec:
    uvx = shutil.which("uvx") or "uvx"
    return ServerSpec(
        name=SERVER_NAME,
        label="Plaid MCP (oficial)",
        transport="stdio",
        target=StdioServerParameters(
            command=uvx,
            args=list(UVX_ARGS),
            # Credenciais via ambiente do subprocesso (não aparecem na lista de processos).
            env={
                "PLAID_CLIENT_ID": settings.plaid_client_id.get_secret_value()
                if settings.plaid_client_id
                else "",
                "PLAID_SECRET": settings.plaid_secret.get_secret_value()
                if settings.plaid_secret
                else "",
            },
        ),
        allowed_tools=PLAID_OFFICIAL_ALLOWED_TOOLS,
        mode="legacy",  # servidor SDK 1.x: handshake `initialize` clássico
    )


def parse_sandbox_item(text: str) -> SandboxItem:
    """Extrai token e item_id do texto devolvido pela ferramenta oficial."""
    if text.startswith("Error"):
        raise MCPError(f"Plaid recusou a criação do Item: {text[:200]}")
    token, item = _TOKEN_RE.search(text), _ITEM_RE.search(text)
    if not token or not item:
        raise MCPError("Resposta inesperada de get_sandbox_access_token.")
    return SandboxItem(access_token=token.group(1), item_id=item.group(1))


def create_sandbox_item(manager: MCPClientManager) -> SandboxItem:
    """Cria um Item Sandbox com o produto `transactions` via MCP oficial."""
    result = manager.call_tool(
        SERVER_NAME, "get_sandbox_access_token", {"initial_products": "transactions"}
    )
    return parse_sandbox_item(result.text)
