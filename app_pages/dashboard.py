"""Dashboard: indicadores calculados a partir dos dados reais da Plaid (via MCP)."""

import streamlit as st

from components import charts
from components.sidebar import period_filter
from components.state import load_accounts, load_transactions, require_data
from components.tables import escape_markdown_money, show_table, transactions_display
from services import analytics_service as an
from services.account_service import summarize_balances
from services.transaction_service import filter_frame
from utils.formatters import GROUP_LABELS, category_label, format_money_map

accounts = require_data(load_accounts)
frame, complete = require_data(load_transactions)
start, end, period_text = period_filter(frame)
period = filter_frame(frame, start=start, end=end)

summary = summarize_balances(accounts)
totals = an.period_totals(period)
expenses_total = totals.get("despesa", {})
income_total = totals.get("receita", {})

if not complete:
    st.warning(
        "A Plaid ainda está carregando o histórico deste Item; os números podem estar incompletos.",
        icon=":material/hourglass_top:",
    )

st.caption(f"Período: {period_text} · valores na moeda original, sem conversão")

# ------------------------------------------------------------------ KPIs
with st.grid(4, min_column_width=200, gap="medium"):
    st.metric(
        "Saldo em contas",
        escape_markdown_money(format_money_map(summary.cash_current)),
        help="Soma do saldo atual das contas bancárias (depósito). Dívidas de cartão, "
        "empréstimos e investimentos não entram neste total.",
        border=True,
        height="stretch",
        icon=":material/account_balance:",
    )
    groups = ", ".join(
        f"{v} {GROUP_LABELS[k].lower()}" for k, v in summary.accounts_by_group.items()
    )
    st.metric(
        "Contas conectadas",
        summary.total_accounts,
        help=groups,
        border=True,
        height="stretch",
        icon=":material/link:",
    )
    st.metric(
        "Despesas no período",
        escape_markdown_money(format_money_map(expenses_total)),
        help="Somente consumo. Pagamentos de dívida e transferências não são despesas.",
        border=True,
        height="stretch",
        icon=":material/shopping_cart:",
    )
    st.metric(
        "Receitas no período",
        escape_markdown_money(format_money_map(income_total)) if income_total else "Nenhuma",
        help="Transações classificadas pela Plaid como renda (INCOME). Este Item Sandbox "
        "não possui receitas registradas.",
        border=True,
        height="stretch",
        icon=":material/payments:",
    )

# Separados do saldo em contas: dívida e crédito NUNCA são dinheiro disponível.
with st.container(horizontal=True, gap="small"):
    for label, values, color in (
        ("Dívida de cartões", summary.credit_debt, "orange"),
        ("Limite livre nos cartões", summary.credit_available, "gray"),
        ("Saldo devedor de empréstimos", summary.loan_debt, "orange"),
        ("Investimentos", summary.investments, "gray"),
    ):
        st.badge(escape_markdown_money(f"{label}: {format_money_map(values)}"), color=color)

# ---------------------------------------------------------------- gráficos
currencies = sorted(period["moeda"].unique()) or ["USD"]
currency = currencies[0]
if len(currencies) > 1:
    currency = st.segmented_control("Moeda", currencies, default=currency, required=True)
period_cur = period[period["moeda"] == currency]

left, right = st.columns(2, gap="medium")
with left, st.container(border=True, height="stretch"):
    st.markdown("**Despesas por categoria**")
    cats = an.spending_by_category(period_cur).assign(
        rotulo=lambda d: d["categoria"].map(category_label)
    )
    charts.horizontal_bars(
        cats, "rotulo", "total", currency, alt="Despesas por categoria", key="dash_cat"
    )

with right, st.container(border=True, height="stretch"):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("**Evolução das despesas**", width="content")
        freq = st.segmented_control(
            "Agrupar por",
            ["D", "W", "M"],
            format_func={"D": "Dia", "W": "Semana", "M": "Mês"}.get,
            default="W",
            required=True,
            key="dash_freq",
            label_visibility="collapsed",
        )
    series = an.spending_over_time(period_cur, freq)
    charts.time_line(
        series,
        "periodo",
        "total",
        currency,
        alt="Evolução das despesas",
        key="dash_time",
        x_label={"D": "Dia", "W": "Semana de", "M": "Mês"}[freq],
    )

# --------------------------------------------------------- últimas transações
with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("**Últimas transações**", width="content")
        st.page_link(
            "app_pages/transactions.py", label="Ver todas", icon=":material/arrow_forward:"
        )
    show_table(transactions_display(period.head(8)), alt="Últimas transações")
