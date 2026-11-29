"""Análise de gastos: os três padrões de consumo (categorias, estabelecimentos, tempo)."""

import streamlit as st

from components import charts
from components.sidebar import period_filter
from components.state import load_transactions, require_data
from components.tables import escape_markdown_money, show_table
from services import analytics_service as an
from services.transaction_service import filter_frame
from utils.formatters import (
    category_label,
    format_date,
    format_money,
    format_percent,
)

frame, complete = require_data(load_transactions)
start, end, period_text = period_filter(frame)
period = filter_frame(frame, start=start, end=end)

st.caption(
    f"Período: {period_text} · considera apenas **despesas de consumo** (pagamentos de dívida e "
    "transferências ficam de fora) · baseado exclusivamente nas transações consultadas na Plaid"
)
if not complete:
    st.warning(
        "Histórico ainda carregando na Plaid; a análise pode estar incompleta.",
        icon=":material/hourglass_top:",
    )

currencies = sorted(an.expenses(period)["moeda"].unique())
if not currencies:
    st.info("Nenhuma despesa de consumo no período selecionado.", icon=":material/info:")
    st.stop()
currency = currencies[0]
if len(currencies) > 1:
    currency = st.segmented_control("Moeda", currencies, default=currency, required=True)
data = period[period["moeda"] == currency]
patterns = an.spending_patterns(data)["por_moeda"][currency]

with st.grid(4, min_column_width=190, gap="medium"):
    st.metric(
        "Total de despesas",
        escape_markdown_money(format_money(patterns["total_gastos"], currency)),
        border=True,
        height="stretch",
        help=f"{patterns['quantidade']} transações de consumo",
    )
    st.metric(
        "Média semanal",
        escape_markdown_money(format_money(patterns["media_semanal"], currency)),
        border=True,
        height="stretch",
    )
    st.metric(
        "Últimos 30 dias",
        escape_markdown_money(format_money(patterns["janela_recente"]["total"], currency)),
        delta=patterns["variacao_pct"] if patterns["variacao_pct"] is not None else None,
        delta_color="inverse",  # gastar mais é ruim -> vermelho
        format=None,
        delta_description=f"vs. {format_date(patterns['janela_anterior']['inicio'])}–"
        f"{format_date(patterns['janela_anterior']['fim'])} (%)",
        border=True,
        height="stretch",
        help=f"{format_date(patterns['janela_recente']['inicio'])} a "
        f"{format_date(patterns['janela_recente']['fim'])}",
    )
    st.metric(
        "Dia com mais gastos",
        patterns["dia_semana_maior_gasto"].capitalize(),
        border=True,
        height="stretch",
    )

tab_cat, tab_merchant, tab_time = st.tabs(
    [
        ":material/category: Categorias",
        ":material/storefront: Estabelecimentos",
        ":material/timeline: Ao longo do tempo",
    ]
)

# -------------------------------------------------------- padrão 1: categorias
with tab_cat:
    cats = an.spending_by_category(data)
    top = cats.iloc[0]
    top_value = format_money(top["total"], currency)
    top_share = format_percent(top["participacao_pct"])
    text = (
        f"**{category_label(top['categoria'])}** é a categoria com maior volume: "
        f"{top_value} ({top_share} das despesas)."
    )
    st.markdown(escape_markdown_money(text))
    charts.horizontal_bars(
        cats.assign(rotulo=cats["categoria"].map(category_label)),
        "rotulo",
        "total",
        currency,
        alt="Despesas por categoria",
        key="an_cat",
    )
    show_table(
        cats.assign(
            Categoria=cats["categoria"].map(category_label),
            Total=[format_money(v, currency) for v in cats["total"]],
            Transações=cats["quantidade"],
            Participação=cats["participacao_pct"].map(format_percent),
        )[["Categoria", "Total", "Transações", "Participação"]],
        alt="Tabela de despesas por categoria",
    )

# ------------------------------------------------- padrão 2: estabelecimentos
with tab_merchant:
    merchants = an.top_merchants(data, n=10)
    st.markdown(
        f"Os **3 maiores estabelecimentos concentram "
        f"{format_percent(patterns['concentracao_top3_estabelecimentos_pct'])}** das despesas."
    )
    tied = patterns["estabelecimentos_empatados_com_o_3o_fora_do_top3"]
    if tied:
        st.caption(f"Empatado(s) com o 3º colocado: {', '.join(tied)}.")
    charts.horizontal_bars(
        merchants,
        "estabelecimento",
        "total",
        currency,
        alt="Despesas por estabelecimento",
        key="an_merchant",
    )
    show_table(
        merchants.assign(
            Estabelecimento=merchants["estabelecimento"],
            Total=[format_money(v, currency) for v in merchants["total"]],
            Transações=merchants["quantidade"],
            **{"Ticket médio": [format_money(v, currency) for v in merchants["ticket_medio"]]},
            Participação=merchants["participacao_pct"].map(format_percent),
        )[["Estabelecimento", "Total", "Transações", "Ticket médio", "Participação"]],
        alt="Tabela de despesas por estabelecimento",
    )

# ----------------------------------------------------- padrão 3: no tempo
with tab_time:
    freq = st.segmented_control(
        "Agrupar por",
        ["D", "W", "M"],
        format_func={"D": "Dia", "W": "Semana", "M": "Mês"}.get,
        default="W",
        required=True,
        key="an_freq",
    )
    series = an.spending_over_time(data, freq)
    peak = patterns["semana_pico"]
    st.markdown(
        f"Semana de pico: **{format_date(peak['inicio'])} a {format_date(peak['fim'])}** "
        f"({format_money(peak['total'], currency)}).".replace("$", r"\$")
    )
    charts.time_line(
        series,
        "periodo",
        "total",
        currency,
        alt="Despesas ao longo do tempo",
        key="an_time",
        x_label={"D": "Dia", "W": "Semana de", "M": "Mês"}[freq],
    )
    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True):
        st.markdown("**Por dia da semana**")
        charts.vertical_bars(
            an.spending_by_weekday(data),
            "dia_semana",
            "total",
            currency,
            alt="Despesas por dia da semana",
            key="an_weekday",
        )
    with right, st.container(border=True):
        st.markdown("**Por conta**")
        charts.horizontal_bars(
            an.spending_by_account(data),
            "conta",
            "total",
            currency,
            alt="Despesas por conta",
            key="an_account",
        )
