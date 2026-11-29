"""Histórico da conversa enviado ao modelo.

Decisão: entre perguntas, guardamos apenas os pares (pergunta, resposta final). Os
resultados brutos das ferramentas ficam só dentro da pergunta em que foram gerados.
Motivos: (1) contexto pequeno e barato; (2) a cada nova pergunta o agente consulta os
dados de novo, em vez de reaproveitar números possivelmente desatualizados.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.llm.base import ChatMessage


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


@dataclass
class Conversation:
    turns: list[Turn] = field(default_factory=list)

    def add(self, question: str, answer: str) -> None:
        self.turns.append(Turn(question=question, answer=answer))

    def history(self, max_turns: int) -> list[ChatMessage]:
        messages: list[ChatMessage] = []
        for turn in self.turns[-max_turns:]:
            messages.append(ChatMessage(role="user", content=turn.question))
            messages.append(ChatMessage(role="assistant", content=turn.answer))
        return messages

    def clear(self) -> None:
        self.turns.clear()
