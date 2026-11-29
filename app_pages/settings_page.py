"""Configurações: status das conexões MCP, ferramentas descobertas e modelo de linguagem.

Nenhum segredo é exibido: apenas nomes de variáveis, presença (sim/não) e metadados.
"""

from urllib.parse import urlparse

import streamlit as st

from components.sidebar import _STATE_BADGE
from components.state import get_llm_provider, get_runtime, reconnect_mcp, refresh_data
from config.settings import get_settings

settings = get_settings()
runtime = get_runtime()

with st.container(horizontal=True, gap="small"):
    if st.button("Reconectar servidores MCP", icon=":material/sync:"):
        reconnect_mcp()
        st.rerun()
    if st.button("Limpar cache de dados", icon=":material/delete_sweep:"):
        refresh_data()
        st.toast("Cache limpo. Os dados serão consultados novamente.", icon=":material/check:")

st.subheader("Servidores MCP")
for status in runtime.manager.status().values():
    text, color, icon = _STATE_BADGE[status.state]
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.markdown(f"**{status.spec.label}**")
            st.badge(text, color=color, icon=icon)
            st.badge(status.spec.transport, color="gray")
        if status.error:
            st.error(status.error, icon=":material/error:")
        st.caption(
            f"{len(status.tools)} ferramenta(s) liberada(s) · "
            f"{len(status.ignored_tools)} bloqueada(s) pela allowlist"
        )
        with st.expander("Ferramentas liberadas e schemas", icon=":material/build:"):
            for tool in status.tools:
                ro = " · somente leitura" if tool.read_only else ""
                st.markdown(f"**`{tool.name}`**{ro}")
                st.caption(tool.description.splitlines()[0][:200] if tool.description else "")
                st.json(tool.input_schema, expanded=False)
        if status.ignored_tools:
            with st.expander("Ferramentas bloqueadas", icon=":material/block:"):
                st.caption(", ".join(f"`{n}`" for n in status.ignored_tools))

if runtime.item:
    st.caption(f"Item Sandbox atual: `{runtime.item.item_id}` (recriado a cada inicialização)")
for error in runtime.errors:
    st.error(error, icon=":material/warning:")

st.subheader("Modelo de linguagem")
base_url = settings.resolved_llm_base_url
with st.container(border=True):
    with st.grid(2, min_column_width=220):
        st.markdown(f"**Provedor:** `{settings.llm_provider}`")
        st.markdown(f"**Endpoint:** `{urlparse(base_url).netloc if base_url else '—'}`")
        st.markdown(f"**Modelo:** `{settings.llm_model or '—'}`")
        st.markdown(f"**Reserva (limite 429):** `{settings.llm_fallback_model or '—'}`")
    if get_llm_provider() is None:
        st.error(
            f"Configuração incompleta: {', '.join(settings.missing_llm())}.",
            icon=":material/error:",
        )

st.subheader("Credenciais e segurança")
with st.container(border=True):
    plaid_missing = settings.missing_plaid()
    st.markdown(
        f"- **Plaid:** ambiente `{settings.plaid_env}` · credenciais "
        f"{'presentes' if not plaid_missing else 'ausentes: ' + ', '.join(plaid_missing)}\n"
        f"- **Modelo:** chave {'presente' if settings.llm_api_key else 'ausente'}\n"
        "- Credenciais ficam só no servidor (variáveis de ambiente) e nunca são enviadas ao "
        "modelo de linguagem, exibidas ou registradas em log.\n"
        "- O agente só acessa ferramentas de leitura; nenhuma operação movimenta dinheiro."
    )
