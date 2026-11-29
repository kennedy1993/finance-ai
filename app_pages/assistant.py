"""Chat com o assistente financeiro (st.chat_message + st.chat_input + st.session_state).

Fluxo de uma pergunta nesta página:
    st.chat_input -> FinancialAgent.respond() -> (LLM <-> ferramentas -> serviços -> MCP)
    -> texto + tabelas/gráficos + rastro -> st.session_state.messages (histórico visual)
"""

import streamlit as st

from components.artifacts import (
    render_artifacts,
    render_trace,
    render_trace_steps,
    trace_label,
)
from components.state import get_agent, get_conversation
from components.tables import escape_markdown_money

SUGGESTIONS = {
    ":blue[:material/account_balance:] Saldo total": "Qual é o meu saldo total?",
    ":green[:material/receipt_long:] Últimas transações": "Quais foram minhas últimas transações?",
    ":orange[:material/trending_up:] 5 maiores despesas": "Mostre minhas cinco maiores despesas.",
    ":violet[:material/category:] Gastos por categoria": "Compare meus gastos por categoria.",
    ":red[:material/credit_card:] Dívida do cartão": "Qual é o saldo devedor do meu cartão de crédito?",
    ":gray[:material/insights:] Padrões de consumo": "Quais são meus padrões de consumo?",
}

if "messages" not in st.session_state:
    st.session_state.messages = []

agent = get_agent()
conversation = get_conversation()

with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(
        "Pergunte em português sobre contas, saldos e gastos. O assistente consulta os dados "
        "via MCP e não executa operações financeiras."
    )
    if st.session_state.messages and st.button(
        "Nova conversa", icon=":material/restart_alt:", type="tertiary"
    ):
        st.session_state.messages = []
        conversation.clear()
        st.rerun()

if agent is None:
    st.error(
        "O assistente precisa do modelo de linguagem configurado (LLM_API_KEY, LLM_MODEL) e "
        "do servidor MCP finance-data conectado. Veja a página Configurações.",
        icon=":material/smart_toy:",
        title="Assistente indisponível",
    )
    st.page_link(
        "app_pages/settings_page.py", label="Abrir Configurações", icon=":material/settings:"
    )
    st.stop()

# ----------------------------------------------------------- histórico visual
for i, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant":
            render_trace(msg.get("trace", []), msg.get("model", ""))
        st.markdown(escape_markdown_money(msg["content"]))
        if msg.get("artifacts"):
            render_artifacts(msg["artifacts"], key_prefix=f"hist_{i}")

# --------------------------------------------------------------- nova pergunta
prompt = st.chat_input(
    "Ex.: Quanto gastei com alimentação?", submit_mode="disable", key="chat_prompt"
)

if not st.session_state.messages:
    suggestions = st.empty()
    selected = suggestions.pills(
        "Sugestões", list(SUGGESTIONS), label_visibility="collapsed", key="suggestion"
    )
    if selected and not prompt:
        prompt = SUGGESTIONS[selected]
    if prompt:
        suggestions.empty()

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(escape_markdown_money(prompt))

    with st.chat_message("assistant"):
        # O indicador de progresso vira o rastro das ferramentas quando a consulta termina.
        with st.status(":shimmer[Consultando seus dados]", type="compact") as status:
            answer = agent.respond(conversation, prompt)
            render_trace_steps(answer.trace, answer.model)
            status.update(
                label="Falha na consulta" if answer.failed else trace_label(answer.trace),
                state="error" if answer.failed else "complete",
            )
        st.markdown(escape_markdown_money(answer.text))
        index = len(st.session_state.messages)
        if answer.artifacts:
            render_artifacts(answer.artifacts, key_prefix=f"hist_{index}")

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": answer.text,
            "artifacts": answer.artifacts,
            "trace": answer.trace,
            "model": answer.model,
        }
    )
