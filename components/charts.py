"""Gráficos Plotly com padrão visual único.

Regras aplicadas (diretrizes de visualização):
- Uma série por gráfico, na cor do tema (`theme="streamlit"` aplica a paleta do app,
  inclusive no modo escuro) — sem legenda desnecessária.
- Comparação de magnitudes -> barras horizontais ordenadas (maior em cima).
- Evolução no tempo -> linha de 2px com marcadores de 8px.
- Números em pt-BR (`separators=",."` -> 1.234,56) e moeda explícita no tooltip/eixo.
- Grade discreta, sem eixo duplo, tooltip em toda marca.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.formatters import CURRENCY_SYMBOLS


def _symbol(currency: str | None) -> str:
    return CURRENCY_SYMBOLS.get((currency or "").upper(), currency or "")


def _layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        separators=",.",  # decimal com vírgula, milhar com ponto (pt-BR)
        height=height,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        showlegend=False,
        hoverlabel={"namelength": -1},
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(zeroline=False)
    return fig


def horizontal_bars(
    df: pd.DataFrame, label: str, value: str, currency: str | None, *, alt: str, key: str
) -> None:
    """Magnitudes por item (categoria, estabelecimento, conta): maior no topo."""
    if df.empty:
        st.info("Sem dados para o gráfico no período.", icon=":material/info:")
        return
    data = df.sort_values(value, ascending=True)
    sym = _symbol(currency)
    fig = go.Figure(
        go.Bar(
            x=data[value],
            y=data[label],
            orientation="h",
            marker={"cornerradius": 4},
            hovertemplate=f"%{{y}}<br>{sym} %{{x:,.2f}}<extra></extra>",
        )
    )
    _layout(fig, height=max(220, 34 * len(data) + 40))
    fig.update_xaxes(showgrid=True, tickprefix=f"{sym} ", tickformat=",.0f")
    fig.update_yaxes(showgrid=False)
    st.plotly_chart(fig, theme="streamlit", alt=alt, key=key, config={"displayModeBar": False})


def time_line(
    df: pd.DataFrame, x: str, value: str, currency: str | None, *, alt: str, key: str, x_label: str
) -> None:
    """Evolução no tempo (uma série)."""
    if df.empty:
        st.info("Sem dados para o gráfico no período.", icon=":material/info:")
        return
    sym = _symbol(currency)
    fig = go.Figure(
        go.Scatter(
            x=df[x],
            y=df[value],
            mode="lines+markers",
            line={"width": 2},
            marker={"size": 8},
            hovertemplate=f"{x_label}: %{{x|%d/%m/%Y}}<br>{sym} %{{y:,.2f}}<extra></extra>",
        )
    )
    _layout(fig, height=300)
    fig.update_xaxes(tickformat="%d/%m/%y")
    fig.update_yaxes(showgrid=True, tickprefix=f"{sym} ", tickformat=",.0f", rangemode="tozero")
    fig.update_layout(hovermode="x")
    st.plotly_chart(fig, theme="streamlit", alt=alt, key=key, config={"displayModeBar": False})


def vertical_bars(
    df: pd.DataFrame, label: str, value: str, currency: str | None, *, alt: str, key: str
) -> None:
    """Categorias com ordem natural (ex.: dias da semana)."""
    if df.empty:
        st.info("Sem dados para o gráfico no período.", icon=":material/info:")
        return
    sym = _symbol(currency)
    fig = go.Figure(
        go.Bar(
            x=df[label],
            y=df[value],
            marker={"cornerradius": 4},
            hovertemplate=f"%{{x}}<br>{sym} %{{y:,.2f}}<extra></extra>",
        )
    )
    _layout(fig, height=280)
    fig.update_yaxes(showgrid=True, tickprefix=f"{sym} ", tickformat=",.0f")
    st.plotly_chart(fig, theme="streamlit", alt=alt, key=key, config={"displayModeBar": False})
