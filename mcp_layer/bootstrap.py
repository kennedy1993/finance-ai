"""Sequência de inicialização das conexões MCP.

Ordem (e por quê):
1. Pluggy (HTTP)        — independente; se cair, o resto continua.
2. Plaid oficial (STDIO) — necessário para criar o Item Sandbox.
3. Cria o Item Sandbox  — via ferramenta MCP `get_sandbox_access_token`.
4. finance-data (STDIO)  — só pode iniciar depois, pois recebe o access_token.

Falhas não interrompem a aplicação: ficam em `MCPRuntime.errors` e no status de
cada servidor, para a interface exibir "indisponível" de forma clara.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from config.settings import Settings
from mcp_layer import finance_data_client, plaid_client, pluggy_client
from mcp_layer.client_manager import MCPClientManager, MCPError, ServerState
from mcp_layer.plaid_client import SandboxItem

log = logging.getLogger(__name__)


@dataclass
class MCPRuntime:
    manager: MCPClientManager
    item: SandboxItem | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def finance_data_ready(self) -> bool:
        return self.manager.is_connected(finance_data_client.SERVER_NAME)


def start_mcp(settings: Settings) -> MCPRuntime:
    manager = MCPClientManager(
        connect_timeout_s=settings.mcp_connect_timeout_s,
        call_timeout_s=settings.mcp_call_timeout_s,
    )
    runtime = MCPRuntime(manager=manager)

    manager.connect(pluggy_client.build_spec(settings))

    missing = settings.missing_plaid()
    if missing:
        runtime.errors.append(f"Credenciais Plaid ausentes: {', '.join(missing)}.")
        return runtime

    plaid_status = manager.connect(plaid_client.build_spec(settings))
    if plaid_status.state != ServerState.CONNECTED:
        runtime.errors.append("Servidor MCP oficial da Plaid indisponível.")
        return runtime

    try:
        runtime.item = plaid_client.create_sandbox_item(manager)
    except MCPError as exc:
        runtime.errors.append(str(exc))
        return runtime

    manager.connect(finance_data_client.build_spec(settings, runtime.item))
    if not runtime.finance_data_ready:
        runtime.errors.append("Servidor MCP finance-data indisponível.")
        return runtime

    # Pré-carga: a 1ª sincronização espera o histórico completo da Plaid (alguns
    # segundos). Fazê-la aqui evita essa espera na primeira pergunta do usuário.
    try:
        manager.call_tool(finance_data_client.SERVER_NAME, "get_transactions")
    except MCPError as exc:
        log.warning("Pré-carga de transações falhou: %s", exc)
    return runtime
