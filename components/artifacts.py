"""Exibição das tabelas/gráficos e do rastro de ferramentas produzidos pelo agente."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components import charts
from core.ai_agent import ToolTrace
from core.tools import Artifact

# Colunas técnicas que não precisam aparecer (o valor formatado já está em *_fmt).
_HIDDEN = {"total", "valor", "codigo", "saldo_atual", "saldo_disponivel", "significado"}
_RENAME = {
    "total_fmt": "total",
    "valor_fmt": "valor",
    "ticket_medio_fmt": "ticket médio",
    "participacao_pct": "participação (%)",
    "participacao_na_categoria_pct": "participação (%)",
}


def _display(df: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in df.columns if c not in _HIDDEN]
    return df[cols].rename(columns=_RENAME)


def render_artifacts(artifacts: list[Artifact], key_prefix: str) -> None:
    for i, art in enumerate(artifacts):
        key = f"{key_prefix}_{i}"
        df = art.data
        if art.chart and not df.empty and art.chart["y"] in df.columns:
            currency = df["moeda"].iloc[0] if "moeda" in df.columns else None
            with st.container(border=True):
                st.markdown(f"**{art.title}**")
                if art.chart["type"] == "line":
                    plot = df.assign(
                        _x=pd.to_datetime(df[art.chart["x"]], format="mixed", dayfirst=True)
                    )
                    charts.time_line(
                        plot,
                        "_x",
                        art.chart["y"],
                        currency,
                        alt=art.title,
                        key=key,
                        x_label="Período",
                    )
                else:
                    charts.horizontal_bars(
                        df, art.chart["x"], art.chart["y"], currency, alt=art.title, key=key
                    )
                with st.expander("Ver tabela", icon=":material/table:"):
                    st.dataframe(_display(df), hide_index=True, alt=art.title)
        elif not df.empty:
            with st.expander(art.title, icon=":material/table:"):
                st.dataframe(_display(df), hide_index=True, alt=art.title)


def trace_label(trace: list[ToolTrace]) -> str:
    if not trace:
        return "Respondido sem consultar ferramentas"
    seconds = sum(t.duration_ms for t in trace) / 1000
    return f"Consultou {len(trace)} ferramenta(s) em {seconds:.1f}s"


def render_trace_steps(trace: list[ToolTrace], model: str) -> None:
    """Uma etapa por ferramenta chamada (transparência sobre a origem dos dados)."""
    for t in trace:
        with st.status(t.name, type="step", state="complete" if t.ok else "error"):
            st.caption(f"Argumentos: `{t.arguments or '{}'}` · {t.duration_ms} ms")
            if t.error:
                st.caption(f":red[{t.error}]")
    if model:
        st.caption(f"Modelo: `{model}`")


def render_trace(trace: list[ToolTrace], model: str) -> None:
    """Rastro recolhido, para mensagens do histórico."""
    with st.expander(trace_label(trace), type="compact", icon=":material/build:"):
        render_trace_steps(trace, model)
