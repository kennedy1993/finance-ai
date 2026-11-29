"""Sidebar: status das conexões MCP e filtro de período compartilhado entre páginas."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from components.state import get_llm_provider, get_runtime, refresh_data
from config.settings import get_settings
from mcp_layer.client_manager import ServerState
from utils.formatters import format_date

_STATE_BADGE = {
    ServerState.CONNECTED: ("conectado", "green", ":material/check_circle:"),
    ServerState.CONNECTING: ("conectando", "blue", ":material/sync:"),
    ServerState.UNAVAILABLE: ("indisponível", "red", ":material/error:"),
    ServerState.STOPPED: ("encerrado", "gray", ":material/stop_circle:"),
}


def render_status() -> None:
    """Indicadores de conexão sempre visíveis (MCP + modelo de linguagem)."""
    runtime = get_runtime()
    st.caption("Conexões")
    for status in runtime.manager.status().values():
        text, color, icon = _STATE_BADGE[status.state]
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.markdown(f"<small>{status.spec.label}</small>", unsafe_allow_html=True)
            st.badge(text, color=color, icon=icon, help=status.error)
    llm_ok = get_llm_provider() is not None
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(
            f"<small>Modelo ({get_settings().llm_provider})</small>", unsafe_allow_html=True
        )
        if llm_ok:
            st.badge("configurado", color="green", icon=":material/check_circle:")
        else:
            st.badge("não configurado", color="red", icon=":material/error:")
    for error in runtime.errors:
        st.caption(f":red[:material/warning: {error}]")
    if st.button("Atualizar dados", icon=":material/refresh:", width="stretch"):
        refresh_data()
        st.rerun()


PRESETS = ["Todo o período", "Mês atual", "Últimos 30 dias", "Personalizado"]


def period_filter(df: pd.DataFrame) -> tuple[date | None, date | None, str]:
    """Filtro de período na sidebar. Retorna (início, fim, descrição legível)."""
    if df.empty:
        return None, None, "sem dados"
    first, last = df["data"].min().date(), df["data"].max().date()
    with st.sidebar:
        st.caption("Período de análise")
        preset = st.segmented_control(
            "Período",
            PRESETS,
            default="Todo o período",
            required=True,
            key="periodo_preset",
            label_visibility="collapsed",
            width="stretch",
        )
        today = date.today()
        if preset == "Mês atual":
            start, end = today.replace(day=1), today
        elif preset == "Últimos 30 dias":
            start, end = today - timedelta(days=29), today
        elif preset == "Personalizado":
            picked = st.date_input(
                "Intervalo",
                value=(first, last),
                min_value=first,
                max_value=last,
                format="DD/MM/YYYY",
                key="periodo_custom",
            )
            start, end = (picked[0], picked[-1]) if picked else (first, last)
        else:
            start, end = first, last
        st.caption(f"Dados disponíveis: {format_date(first)} a {format_date(last)}")
    return start, end, f"{format_date(start)} a {format_date(end)}"
