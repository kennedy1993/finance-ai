"""Etapa 7: valida as 7 perguntas obrigatórias contra os dados reais.

Para cada pergunta:
  1. o agente responde (LLM real + ferramentas + MCP), numa conversa nova;
  2. um GABARITO é calculado direto dos serviços (Pandas sobre os dados do MCP),
     sem passar pelo modelo — é com ele que a resposta é conferida.

Uso:  uv run python scripts/stage7_validation.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import get_settings  # noqa: E402
from core.ai_agent import FinancialAgent  # noqa: E402
from core.conversation import Conversation  # noqa: E402
from core.llm.factory import build_provider  # noqa: E402
from core.tools import FinanceToolbox  # noqa: E402
from mcp_layer import pluggy_client  # noqa: E402
from mcp_layer.bootstrap import start_mcp  # noqa: E402
from models.financial import AccountGroup  # noqa: E402
from services import analytics_service as an  # noqa: E402
from services.account_service import AccountService, summarize_balances  # noqa: E402
from services.data_source import MCPFinanceDataSource  # noqa: E402
from services.transaction_service import TransactionService  # noqa: E402
from utils.formatters import format_date, format_money, format_money_map  # noqa: E402


def ground_truth(accounts, frame) -> dict[str, list[str]]:
    """Gabarito por pergunta, calculado sem o modelo de linguagem."""
    summary = summarize_balances(accounts)
    exp = an.expenses(frame)
    last = frame.sort_values("data", ascending=False, kind="stable").head(5)
    top3 = an.top_expenses(frame, 3)
    cats = an.spending_by_category(frame)
    credit = [a for a in accounts if a.group == AccountGroup.CREDIT]
    first, end = format_date(frame["data"].min()), format_date(frame["data"].max())
    return {
        "Qual é o meu saldo total?": [
            f"saldo atual em contas: {format_money_map(summary.cash_current)}",
            f"disponível em contas: {format_money_map(summary.cash_available)}",
            f"dívida de cartões (não somar): {format_money_map(summary.credit_debt)}",
        ],
        "Quais contas estão conectadas?": [
            f"{len(accounts)} contas: "
            + ", ".join(f"{a.name} ({a.group.value})" for a in accounts),
        ],
        "Quais foram minhas últimas transações?": [
            f"{format_date(r.data)} {r.descricao} {format_money(r.valor, r.moeda)} [{r.tipo}]"
            for r in last.itertuples()
        ],
        "Quais são minhas três maiores despesas?": [
            f"{format_date(r.data)} {r.descricao} {format_money(r.valor, r.moeda)}"
            for r in top3.itertuples()
        ]
        + [f"empatadas fora do top 3: {an.expense_tied_left_out(frame, 3)}"],
        "Qual categoria concentra meus gastos?": [
            f"{r.categoria}: {format_money(r.total, r.moeda)}" for r in cats.head(3).itertuples()
        ],
        "Quanto gastei no período selecionado?": [
            f"período disponível: {first} a {end}",
            f"despesas de consumo: {format_money(exp['valor'].sum(), 'USD')}"
            f" em {len(exp)} transações",
        ],
        "Por que o saldo do meu cartão aparece como dívida?": [
            f"{a.name}: atual (dívida) {format_money(a.balances.current, a.balances.currency)}"
            f" | disponível (limite livre) "
            f"{format_money(a.balances.available, a.balances.currency)}"
            for a in credit
        ],
    }


def main() -> None:
    settings = get_settings()
    runtime = start_mcp(settings)
    try:
        source = MCPFinanceDataSource(runtime.manager)
        accounts_svc, tx_svc = AccountService(source), TransactionService(source)
        truth = ground_truth(accounts_svc.get_accounts(), tx_svc.get_frame())

        docs = None
        if runtime.manager.is_connected(pluggy_client.SERVER_NAME):

            def docs(q: str) -> str:
                return pluggy_client.search_docs(runtime.manager, q, limit=3)

        agent = FinancialAgent(
            build_provider(settings),
            FinanceToolbox(accounts_svc, tx_svc, docs),
            max_tool_rounds=settings.llm_max_tool_rounds,
            history_turns=settings.llm_history_turns,
        )
        for i, (question, expected) in enumerate(truth.items(), 1):
            answer = agent.respond(Conversation(), question)
            print("=" * 78)
            print(f"[{i}] {question}")
            print("GABARITO:")
            for line in expected:
                print(f"  - {line}")
            tools = ", ".join(f"{t.name}({t.arguments})" for t in answer.trace) or "nenhuma"
            print(f"FERRAMENTAS: {tools}")
            print(f"MODELO: {answer.model}{' | FALHOU' if answer.failed else ''}")
            print("RESPOSTA:")
            print(answer.text)
    finally:
        runtime.manager.shutdown()


if __name__ == "__main__":
    main()
