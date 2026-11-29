"""Servidor MCP próprio `finance-data` (STDIO): leitura de contas, saldos e transações.

Iniciado com o mesmo Python do app (`python -m mcp_servers.finance_data_server`),
recebendo credenciais e o access_token do Item pelo ambiente do subprocesso.
"""

from __future__ import annotations

import sys

from mcp.client.stdio import StdioServerParameters

from config.settings import FINANCE_DATA_ALLOWED_TOOLS, PROJECT_ROOT, Settings
from mcp_layer.client_manager import ServerSpec
from mcp_layer.plaid_client import SandboxItem

SERVER_NAME = "finance-data"


def build_spec(settings: Settings, item: SandboxItem) -> ServerSpec:
    return ServerSpec(
        name=SERVER_NAME,
        label="Finance Data MCP (leitura Plaid)",
        transport="stdio",
        target=StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_servers.finance_data_server"],
            cwd=str(PROJECT_ROOT),
            env={
                "PLAID_CLIENT_ID": settings.plaid_client_id.get_secret_value()
                if settings.plaid_client_id
                else "",
                "PLAID_SECRET": settings.plaid_secret.get_secret_value()
                if settings.plaid_secret
                else "",
                "PLAID_ACCESS_TOKEN": item.access_token,
            },
        ),
        allowed_tools=FINANCE_DATA_ALLOWED_TOOLS,
    )
