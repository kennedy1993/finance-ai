"""Limite diário de perguntas ao assistente (proteção da cota do provedor de LLM).

Em uma demonstração pública, cada pergunta consome a cota gratuita da chave de API.
O limite por sessão (em `st.session_state`) é contornável recarregando a página; este
contador é global ao processo e zera à meia-noite, então protege a cota de verdade.

Valor 0 significa "sem limite" (padrão no uso local).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date


class DailyQuota:
    """Contador de perguntas por dia, seguro entre as threads do Streamlit."""

    def __init__(self, limit: int, today: Callable[[], date] = date.today) -> None:
        if limit < 0:
            raise ValueError("O limite não pode ser negativo.")
        self._limit = limit
        self._today = today
        self._day = today()
        self._used = 0
        self._lock = threading.Lock()

    @property
    def unlimited(self) -> bool:
        return self._limit == 0

    def _roll(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._used = today, 0

    def try_consume(self) -> bool:
        """Reserva uma pergunta; False se o limite do dia já foi atingido."""
        if self.unlimited:
            return True
        with self._lock:
            self._roll()
            if self._used >= self._limit:
                return False
            self._used += 1
            return True

    def release(self) -> None:
        """Devolve uma pergunta reservada que falhou (ex.: erro do provedor)."""
        if self.unlimited:
            return
        with self._lock:
            self._roll()
            self._used = max(0, self._used - 1)

    def remaining(self) -> int | None:
        """Perguntas restantes hoje; None quando não há limite."""
        if self.unlimited:
            return None
        with self._lock:
            self._roll()
            return self._limit - self._used
