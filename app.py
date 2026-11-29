"""Ponto de entrada do Finance AI.

Responsabilidades deste arquivo (e só estas):
1. Configurar a página e a navegação entre as seções (`st.navigation`).
2. Exibir elementos comuns a todas as páginas (aviso de demonstração, sidebar).
3. Executar a página selecionada.

Regras de negócio, IA e MCP ficam em seus próprios pacotes.
"""

import logging

import streamlit as st

from components.sidebar import render_status
from components.state import get_runtime
from config.settings import get_settings

logging.basicConfig(level=get_settings().log_level)

st.set_page_config(
    page_title="Finance AI",
    page_icon=":material/account_balance_wallet:",
    layout="wide",
)

PAGES = [
    st.Page(
        "app_pages/dashboard.py",
        title="Dashboard",
        icon=":material/dashboard:",
        default=True,
        help="Visão geral: saldo em contas, despesas, receitas e últimas transações.",
    ),
    st.Page(
        "app_pages/assistant.py",
        title="Assistente financeiro",
        icon=":material/forum:",
        help="Converse em português com o assistente; ele consulta seus dados via MCP.",
    ),
    st.Page(
        "app_pages/accounts.py",
        title="Minhas contas",
        icon=":material/account_balance:",
        help="Instituição, contas conectadas, tipos, moedas e saldos.",
    ),
    st.Page(
        "app_pages/transactions.py",
        title="Transações",
        icon=":material/receipt_long:",
        help="Lista filtrável de transações com datas, categorias e valores.",
    ),
    st.Page(
        "app_pages/analysis.py",
        title="Análise de gastos",
        icon=":material/insights:",
        help="Padrões de consumo: categorias, estabelecimentos e evolução no tempo.",
    ),
    st.Page(
        "app_pages/settings_page.py",
        title="Configurações",
        icon=":material/settings:",
        help="Status das conexões MCP, ferramentas descobertas e configuração do modelo.",
    ),
]

page = st.navigation(PAGES, position="sidebar")

st.title(page.title, icon=page.icon)
st.warning(
    "Ambiente de demonstração: todos os dados bancários apresentados são fictícios "
    "e provenientes do ambiente Sandbox da Plaid.",
    icon=":material/science:",
)

# Inicializa (uma vez por processo) as conexões MCP; nas próximas execuções é instantâneo.
get_runtime()

with st.sidebar:
    st.subheader(":material/account_balance_wallet: Finance AI", divider="blue")
    render_status()

page.run()
