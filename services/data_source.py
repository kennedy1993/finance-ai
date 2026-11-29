"""Fonte de dados dos serviços financeiros.

Os serviços dependem do protocolo `FinanceDataSource`, não do MCP diretamente.
Em produção: `MCPFinanceDataSource` (chama o servidor `finance-data`).
Nos testes: uma fonte falsa com dados fixos — sem rede, sem Plaid.
"""

from __future__ import annotations

from typing import Any, Protocol

from mcp_layer.client_manager import MCPClientManager, MCPError
from mcp_layer.finance_data_client import SERVER_NAME


class DataUnavailableError(RuntimeError):
    """Os dados não puderam ser obtidos (mensagem segura para exibir ao usuário)."""


class FinanceDataSource(Protocol):
    def fetch(self, tool: str) -> dict[str, Any]: ...


class MCPFinanceDataSource:
    def __init__(self, manager: MCPClientManager) -> None:
        self._manager = manager

    def fetch(self, tool: str) -> dict[str, Any]:
        try:
            result = self._manager.call_tool(SERVER_NAME, tool)
        except MCPError as exc:
            raise DataUnavailableError(str(exc)) from None
        if not isinstance(result.structured, dict):
            raise DataUnavailableError(f"Resposta inesperada de {SERVER_NAME}.{tool}.")
        return result.structured
