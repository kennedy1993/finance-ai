"""Contrato neutro entre o agente e qualquer provedor de modelo de linguagem.

O agente só conhece estes tipos. Cada provedor (Groq, xAI, OpenAI, Anthropic...)
traduz de/para o formato da sua API. Trocar de provedor = escrever outra classe que
implemente `LLMProvider`, sem tocar no agente, nas ferramentas ou nos serviços.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON em texto, exatamente como o modelo gerou (validado depois)


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None  # para role="tool"


@dataclass(frozen=True)
class ToolSpec:
    """Definição de ferramenta apresentada ao modelo (JSON Schema dos parâmetros)."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)


class LLMError(RuntimeError):
    """Falha do provedor com mensagem segura para o usuário (sem chaves/cabeçalhos)."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMProvider(Protocol):
    @property
    def name(self) -> str: ...

    def complete(self, messages: list[ChatMessage], tools: list[ToolSpec]) -> LLMResponse: ...
