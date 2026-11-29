"""Ponte entre o Streamlit e as camadas de MCP, serviços e IA.

Ciclo de vida (por que cada cache):
- `get_runtime()`  -> `st.cache_resource`: UMA instância por processo do servidor.
  Mantém os subprocessos MCP vivos entre reruns e entre usuários; `on_release`
  encerra as sessões quando o recurso é descartado (ex.: botão "Reconectar").
- `load_*()`       -> `st.cache_data(ttl=...)`: os dados da Plaid mudam pouco; evita
  chamar o MCP a cada clique. "Atualizar dados" limpa esse cache.
- Agente e conversa -> `st.session_state`: são POR USUÁRIO (cada aba tem o seu
  histórico) e o toolbox guarda cache por pergunta, que não deve ser compartilhado.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import get_settings
from core.ai_agent import FinancialAgent
from core.conversation import Conversation
from core.llm.base import LLMError, LLMProvider
from core.llm.factory import build_provider
from core.quota import DailyQuota
from core.tools import FinanceToolbox
from mcp_layer import pluggy_client
from mcp_layer.bootstrap import MCPRuntime, start_mcp
from models.financial import Account, ItemInfo
from services.account_service import AccountService
from services.data_source import DataUnavailableError, MCPFinanceDataSource
from services.transaction_service import TransactionService

DATA_TTL_S = 600


def _release_runtime(runtime: MCPRuntime) -> None:
    runtime.manager.shutdown()


@st.cache_resource(
    show_spinner="Conectando aos servidores MCP e preparando o Item Sandbox...",
    on_release=_release_runtime,
)
def get_runtime() -> MCPRuntime:
    return start_mcp(get_settings())


def _services() -> tuple[AccountService, TransactionService]:
    source = MCPFinanceDataSource(get_runtime().manager)
    return AccountService(source), TransactionService(source)


@st.cache_data(ttl=DATA_TTL_S, show_spinner="Consultando contas na Plaid...")
def load_accounts() -> list[Account]:
    return _services()[0].get_accounts()


@st.cache_data(ttl=DATA_TTL_S, show_spinner=False)
def load_item_info() -> ItemInfo:
    return _services()[0].get_item_info()


@st.cache_data(ttl=DATA_TTL_S, show_spinner="Consultando transações na Plaid...")
def load_transactions() -> tuple[pd.DataFrame, bool]:
    """(DataFrame classificado, histórico completo?)"""
    accounts = load_accounts()
    service = _services()[1]
    frame = service.get_frame(accounts)
    return frame, service.last_complete


def refresh_data() -> None:
    st.cache_data.clear()


def reconnect_mcp() -> None:
    get_runtime.clear()  # dispara on_release -> encerra as sessões antigas
    st.cache_data.clear()
    st.session_state.pop("agent", None)


def require_data(loader):
    """Executa um loader; se os dados estiverem indisponíveis, explica e interrompe a página."""
    try:
        return loader()
    except DataUnavailableError as exc:
        st.error(
            f"Não foi possível obter os dados bancários: {exc}",
            icon=":material/cloud_off:",
            title="Dados indisponíveis",
        )
        st.page_link(
            "app_pages/settings_page.py",
            label="Ver status das conexões",
            icon=":material/settings:",
        )
        st.stop()


# --------------------------------------------------------------------- agente
@st.cache_resource(show_spinner=False)
def get_llm_provider() -> LLMProvider | None:
    try:
        return build_provider(get_settings())
    except LLMError:
        return None


def get_agent() -> FinancialAgent | None:
    if "agent" not in st.session_state:
        provider = get_llm_provider()
        runtime = get_runtime()
        if provider is None or not runtime.finance_data_ready:
            return None
        docs = None
        if runtime.manager.is_connected(pluggy_client.SERVER_NAME):

            def docs(question: str) -> str:
                return pluggy_client.search_docs(runtime.manager, question, limit=3)

        accounts, transactions = _services()
        settings = get_settings()
        st.session_state.agent = FinancialAgent(
            provider,
            FinanceToolbox(accounts, transactions, docs),
            max_tool_rounds=settings.llm_max_tool_rounds,
            history_turns=settings.llm_history_turns,
        )
    return st.session_state.agent


def get_conversation() -> Conversation:
    if "conversation" not in st.session_state:
        st.session_state.conversation = Conversation()
    return st.session_state.conversation


@st.cache_resource(show_spinner=False)
def get_daily_quota() -> DailyQuota:
    """Contador diário compartilhado por todos os visitantes (um por processo)."""
    return DailyQuota(get_settings().max_questions_per_day)
