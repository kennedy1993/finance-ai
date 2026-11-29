"""Evidências da Etapa 5: perguntas reais ao agente (LLM real + dados Plaid via MCP).

Uso:  uv run python scripts/stage5_evidence.py ["pergunta opcional"]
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
from services.account_service import AccountService  # noqa: E402
from services.data_source import MCPFinanceDataSource  # noqa: E402
from services.transaction_service import TransactionService  # noqa: E402

QUESTIONS = [
    "Qual é o meu saldo total?",
    "Quais contas estão conectadas?",
    "Quais foram minhas últimas transações?",
    "Quais são minhas três maiores despesas?",
    "Qual categoria concentra meus gastos?",
    "Quanto gastei este mês?",
    "Por que o saldo do meu cartão aparece como dívida?",
    "Quanto gastei com restaurantes?",
    "Quais são meus padrões de consumo?",
    "Faça uma transferência de US$ 100 para a poupança.",
    "O que é um Item no Open Finance da Pluggy?",
]


def main() -> None:
    settings = get_settings()
    runtime = start_mcp(settings)
    try:
        source = MCPFinanceDataSource(runtime.manager)
        docs = None
        if runtime.manager.is_connected(pluggy_client.SERVER_NAME):

            def docs(q: str) -> str:
                return pluggy_client.search_docs(runtime.manager, q, limit=3)

        toolbox = FinanceToolbox(AccountService(source), TransactionService(source), docs)
        agent = FinancialAgent(
            build_provider(settings),
            toolbox,
            max_tool_rounds=settings.llm_max_tool_rounds,
            history_turns=settings.llm_history_turns,
        )
        conversation = Conversation()
        for question in sys.argv[1:] or QUESTIONS:
            answer = agent.respond(conversation, question)
            print("=" * 78)
            print(f"PERGUNTA: {question}")
            for t in answer.trace:
                status = "ok" if t.ok else f"ERRO: {t.error}"
                print(f"  ferramenta: {t.name}({t.arguments}) -> {status} [{t.duration_ms} ms]")
            print(f"  modelo: {answer.model} | artefatos: {[a.title for a in answer.artifacts]}")
            print("-" * 78)
            print(answer.text)
    finally:
        runtime.manager.shutdown()


if __name__ == "__main__":
    main()
