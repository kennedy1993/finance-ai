"""Validação de parâmetros (usados pelas ferramentas do agente e pelos filtros da UI).

O modelo de linguagem PRODUZ argumentos; nada garante que sejam válidos. Todo
argumento passa por um destes modelos antes de chegar aos serviços.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from utils.formatters import CATEGORY_LABELS

MAX_PERIOD_DAYS = 730


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PeriodFilter(_Strict):
    start: date | None = Field(default=None, description="Data inicial (AAAA-MM-DD)")
    end: date | None = Field(default=None, description="Data final (AAAA-MM-DD)")

    @model_validator(mode="after")
    def _check_range(self) -> PeriodFilter:
        if self.start and self.end:
            if self.start > self.end:
                raise ValueError("A data inicial deve ser anterior ou igual à data final.")
            if (self.end - self.start).days > MAX_PERIOD_DAYS:
                raise ValueError(f"O período máximo é de {MAX_PERIOD_DAYS} dias.")
        return self


class TransactionQuery(PeriodFilter):
    category: str | None = Field(default=None, description="Categoria primária Plaid")
    kind: (
        Literal[
            "despesa",
            "pagamento_divida",
            "transferencia_saida",
            "receita",
            "transferencia_entrada",
            "estorno",
        ]
        | None
    ) = None
    limit: int = Field(default=20, ge=1, le=200)

    @field_validator("category")
    @classmethod
    def _known_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.upper().replace(" ", "_")
        if code not in CATEGORY_LABELS:
            raise ValueError(f"Categoria desconhecida: {value}.")
        return code


class CategoryBreakdown(PeriodFilter):
    categoria: str | None = Field(
        default=None,
        description="Opcional: categoria primária Plaid para detalhar por subcategoria "
        "(ex.: FOOD_AND_DRINK separa restaurantes, fast food, cafeterias).",
    )

    @field_validator("categoria")
    @classmethod
    def _known_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.upper().replace(" ", "_")
        if code not in CATEGORY_LABELS:
            raise ValueError(f"Categoria desconhecida: {value}.")
        return code


class TopN(PeriodFilter):
    # Obrigatório: o modelo precisa dizer quantos itens quer (ex.: "três" -> 3); com um
    # padrão implícito, ele exibia 3 itens de uma lista calculada para 5.
    n: int = Field(ge=1, le=50, description="Quantidade de itens pedida pelo usuário")


class TimeSeriesQuery(PeriodFilter):
    freq: Literal["D", "W", "M"] = Field(
        default="W", description="Agrupamento: D (dia), W (semana) ou M (mês)"
    )


class NoArguments(_Strict):
    """Ferramentas sem parâmetros."""


class DocsQuery(_Strict):
    pergunta: str = Field(min_length=3, max_length=300, description="Pergunta sobre Open Finance")
