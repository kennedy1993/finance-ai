"""Minhas contas: instituição, contas e saldos — cada grupo com o significado do seu saldo."""

import pandas as pd
import streamlit as st

from components.state import load_accounts, load_item_info, require_data
from components.tables import escape_markdown_money, show_table
from models.financial import AccountGroup
from services.account_service import summarize_balances
from utils.formatters import format_money, format_money_map

accounts = require_data(load_accounts)
item = require_data(load_item_info)
summary = summarize_balances(accounts)

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.subheader(item.institution_name or "Instituição")
    st.badge(f"ID {item.institution_id}", color="gray")
    st.badge(f"Produtos: {', '.join(item.products) or '—'}", color="blue")
st.caption("Fonte: Plaid Sandbox (/accounts/balance/get e /item/get) via MCP finance-data")

with st.grid(4, min_column_width=200, gap="medium"):
    st.metric(
        "Saldo em contas",
        escape_markdown_money(format_money_map(summary.cash_current)),
        border=True,
        icon=":material/account_balance:",
        height="stretch",
        help="Saldo atual das contas bancárias (depósito).",
    )
    st.metric(
        "Dívida de cartões",
        escape_markdown_money(format_money_map(summary.credit_debt)),
        border=True,
        icon=":material/credit_card:",
        height="stretch",
        help="Saldo atual dos cartões = valor devido. Não é dinheiro disponível.",
    )
    st.metric(
        "Saldo devedor de empréstimos",
        escape_markdown_money(format_money_map(summary.loan_debt)),
        border=True,
        icon=":material/request_quote:",
        height="stretch",
    )
    st.metric(
        "Investimentos",
        escape_markdown_money(format_money_map(summary.investments)),
        border=True,
        icon=":material/savings:",
        height="stretch",
    )

with st.expander("Como interpretar os saldos", icon=":material/help:"):
    st.markdown(
        "- **Conta bancária** — *saldo atual*: dinheiro registrado na conta; *saldo disponível*: "
        "quanto pode ser usado agora (pode ser menor por transações pendentes).\n"
        "- **Cartão de crédito** — *saldo atual* é a **dívida** (valor a pagar); *saldo disponível* "
        "é o **limite livre**, ou seja, crédito — não dinheiro.\n"
        "- **Empréstimo** — *saldo atual* é o **saldo devedor**.\n"
        "- **Investimento** — *saldo atual* é o valor da carteira.\n"
        "- “—” significa que a instituição não informou o campo. Moedas não são convertidas."
    )

SECTIONS = [
    (
        AccountGroup.CASH,
        "Contas bancárias",
        ":material/account_balance:",
        "Saldo atual",
        "Saldo disponível",
    ),
    (
        AccountGroup.CREDIT,
        "Cartões de crédito",
        ":material/credit_card:",
        "Dívida (saldo atual)",
        "Limite livre",
    ),
    (
        AccountGroup.LOAN,
        "Empréstimos",
        ":material/request_quote:",
        "Saldo devedor",
        "Crédito disponível",
    ),
    (
        AccountGroup.INVESTMENT,
        "Investimentos",
        ":material/savings:",
        "Valor da carteira",
        "Disponível",
    ),
    (AccountGroup.OTHER, "Outras", ":material/more_horiz:", "Saldo atual", "Saldo disponível"),
]

for group, title, icon, current_label, available_label in SECTIONS:
    rows = [a for a in accounts if a.group is group]
    if not rows:
        continue
    with st.container(border=True):
        st.markdown(f"{icon} **{title}** ({len(rows)})")
        table = pd.DataFrame(
            {
                "Conta": [a.name for a in rows],
                "Final": [a.mask or "—" for a in rows],
                "Tipo": [a.type for a in rows],
                "Subtipo": [a.subtype or "—" for a in rows],
                "Moeda": [a.balances.currency or "—" for a in rows],
                current_label: [
                    format_money(a.balances.current, a.balances.currency) for a in rows
                ],
                available_label: [
                    format_money(a.balances.available, a.balances.currency) for a in rows
                ],
                "Limite": [format_money(a.balances.limit, a.balances.currency) for a in rows],
                "ID da conta": [a.account_id for a in rows],
            }
        )
        show_table(table, alt=title)
