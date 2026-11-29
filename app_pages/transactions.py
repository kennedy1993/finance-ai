"""Transações: lista filtrável com datas, categorias, descrições, tipos e valores."""

import streamlit as st

from components.sidebar import period_filter
from components.state import load_transactions, require_data
from components.tables import show_table, transactions_display
from services import analytics_service as an
from services.transaction_service import filter_frame
from utils.formatters import KIND_LABELS, category_label, format_money_map

frame, complete = require_data(load_transactions)
start, end, period_text = period_filter(frame)
period = filter_frame(frame, start=start, end=end)

if not complete:
    st.warning(
        "Histórico ainda carregando na Plaid; a lista pode estar incompleta.",
        icon=":material/hourglass_top:",
    )

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        kinds = st.multiselect(
            "Tipo",
            list(KIND_LABELS),
            format_func=KIND_LABELS.get,
            placeholder="Todos os tipos",
            key="tx_kinds",
        )
        categories = st.multiselect(
            "Categoria",
            sorted(period["categoria"].unique()),
            format_func=category_label,
            placeholder="Todas as categorias",
            key="tx_categories",
        )
        accounts = st.multiselect(
            "Conta",
            sorted(period["conta"].unique()),
            placeholder="Todas as contas",
            key="tx_accounts",
        )
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        search = st.text_input(
            "Buscar",
            placeholder="Descrição ou estabelecimento",
            icon=":material/search:",
            key="tx_search",
        )
        order = st.segmented_control(
            "Ordenar por",
            ["Mais recentes", "Maior valor"],
            default="Mais recentes",
            required=True,
            key="tx_order",
        )

filtered = filter_frame(period, kinds=kinds or None, categories=categories or None)
if accounts:
    filtered = filtered[filtered["conta"].isin(accounts)]
if search:
    text = search.strip().lower()
    mask = filtered["descricao"].str.lower().str.contains(text, regex=False) | filtered[
        "estabelecimento"
    ].str.lower().str.contains(text, regex=False)
    filtered = filtered[mask]
if order == "Maior valor":
    filtered = filtered.sort_values(["valor", "data"], ascending=[False, False], kind="stable")

totals = an.period_totals(filtered)
st.caption(
    f"{len(filtered)} transação(ões) · {period_text} · "
    f"Despesas: {format_money_map(totals.get('despesa', {}))} · "
    f"Receitas: {format_money_map(totals.get('receita', {}))}".replace("$", r"\$")
)
st.caption(
    "Convenção Plaid: valores positivos são saídas de dinheiro. Aqui o valor é exibido sem sinal "
    "e a coluna **Tipo** indica se é despesa, receita, pagamento de dívida, transferência ou estorno."
)

display = transactions_display(filtered)
show_table(display, alt="Transações filtradas", height=520)
st.download_button(
    "Baixar CSV",
    display.to_csv(index=False, sep=";").encode("utf-8-sig"),
    file_name="transacoes_finance_ai.csv",
    mime="text/csv",
    icon=":material/download:",
    on_click="ignore",
)
