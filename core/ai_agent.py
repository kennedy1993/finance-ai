"""Agente financeiro: o loop pergunta -> ferramentas -> resposta.

    1. Monta o contexto: prompt de sistema + histórico + pergunta.
    2. Envia ao modelo junto com as definições das ferramentas.
    3. Se o modelo pedir ferramentas: valida e executa cada uma (FinanceToolbox ->
       serviços -> MCP) e devolve os resultados como mensagens `tool`.
    4. Repete até o modelo responder em texto (ou até o limite de rodadas).
    5. Retorna o texto + tabelas/gráficos + o rastro das ferramentas usadas.

Independente do Streamlit: recebe um `LLMProvider` e um `FinanceToolbox`.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from core.conversation import Conversation
from core.llm.base import ChatMessage, LLMError, LLMProvider
from core.llm.openai_compatible import parse_arguments
from core.prompts import build_system_prompt
from core.tools import Artifact, FinanceToolbox, ToolExecutionError
from mcp_layer.client_manager import MCPError
from services.data_source import DataUnavailableError

log = logging.getLogger(__name__)

NO_ANSWER = (
    "Não consegui elaborar uma resposta com segurança a partir dos dados consultados. "
    "Tente reformular a pergunta."
)


@dataclass(frozen=True)
class ToolTrace:
    name: str
    arguments: dict[str, Any]
    ok: bool
    error: str | None = None
    duration_ms: int = 0


@dataclass
class AgentAnswer:
    text: str
    artifacts: list[Artifact] = field(default_factory=list)
    trace: list[ToolTrace] = field(default_factory=list)
    model: str = ""
    failed: bool = False


class FinancialAgent:
    def __init__(
        self,
        provider: LLMProvider,
        toolbox: FinanceToolbox,
        *,
        max_tool_rounds: int = 6,
        history_turns: int = 8,
        clock: Callable[[], date] = date.today,
    ) -> None:
        self._provider = provider
        self._toolbox = toolbox
        self._max_rounds = max_tool_rounds
        self._history_turns = history_turns
        self._clock = clock

    def respond(self, conversation: Conversation, question: str) -> AgentAnswer:
        question = question.strip()
        if not question:
            return AgentAnswer(text="Digite uma pergunta.", failed=True)

        self._toolbox.reset_cache()  # dados frescos a cada pergunta
        messages: list[ChatMessage] = [
            ChatMessage(role="system", content=build_system_prompt(self._clock())),
            *conversation.history(self._history_turns),
            ChatMessage(role="user", content=question),
        ]
        answer = AgentAnswer(text="")
        specs = self._toolbox.specs()

        try:
            for round_number in range(self._max_rounds + 1):
                # Na última rodada, sem ferramentas: obriga a responder com o que já tem.
                tools = specs if round_number < self._max_rounds else []
                response = self._provider.complete(messages, tools)
                answer.model = response.model

                if not response.tool_calls:
                    answer.text = _clean_text(response.content) or NO_ANSWER
                    break

                messages.append(
                    ChatMessage(
                        role="assistant", content=response.content, tool_calls=response.tool_calls
                    )
                )
                for call in response.tool_calls:
                    content = self._run_tool(call.name, call.arguments, answer)
                    messages.append(ChatMessage(role="tool", content=content, tool_call_id=call.id))
        except LLMError as exc:
            answer.text = (
                f"Não foi possível consultar o modelo de linguagem: {exc} "
                "Nenhuma informação financeira foi gerada sem dados."
            )
            answer.failed = True

        if not answer.failed:
            conversation.add(question, answer.text)
        return answer

    def _run_tool(self, name: str, raw_arguments: str, answer: AgentAnswer) -> str:
        """Executa uma ferramenta e devolve o texto para a mensagem `tool`."""
        started = time.perf_counter()
        arguments: dict[str, Any] = {}
        try:
            arguments = parse_arguments(raw_arguments)
            output = self._toolbox.execute(name, arguments)
        except (ValueError, json.JSONDecodeError):
            error = "Argumentos não são um JSON válido."
        except (ToolExecutionError, DataUnavailableError, MCPError) as exc:
            error = str(exc)
        except Exception as exc:  # falha inesperada: registra, mas não vaza detalhes
            log.exception("Falha inesperada na ferramenta %s", name)
            error = f"Falha interna ao executar a ferramenta ({type(exc).__name__})."
        else:
            answer.artifacts.extend(output.artifacts)
            answer.trace.append(
                ToolTrace(name, arguments, ok=True, duration_ms=_elapsed_ms(started))
            )
            return output.to_model_text()

        answer.trace.append(
            ToolTrace(name, arguments, ok=False, error=error, duration_ms=_elapsed_ms(started))
        )
        return json.dumps(
            {"erro": error, "instrucao": "Informe a falha ao usuário; não invente dados."},
            ensure_ascii=False,
        )


_CITATION_MARKS = re.compile(r"【[^】]*】")


def _clean_text(text: str) -> str:
    """Remove marcas de citação internas que alguns modelos (ex.: gpt-oss) deixam vazar."""
    return _CITATION_MARKS.sub("", text or "").strip()


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
