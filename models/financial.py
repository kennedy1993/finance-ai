"""Modelos padronizados dos dados financeiros.

Convertem o JSON bruto da Plaid (via MCP `finance-data`) em objetos validados e
carregam a SEMÂNTICA de cada campo — o resto do sistema não precisa conhecer as
regras da Plaid para interpretar um saldo ou o sinal de uma transação.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class AccountGroup(StrEnum):
    """Agrupamento de contas pela natureza do saldo."""

    CASH = "conta"  # depository: dinheiro do usuário
    CREDIT = "cartao"  # credit: `current` é DÍVIDA, `available` é LIMITE livre
    LOAN = "emprestimo"  # loan: `current` é SALDO DEVEDOR
    INVESTMENT = "investimento"  # investment/brokerage: valor da carteira
    OTHER = "outro"

    @classmethod
    def from_plaid_type(cls, account_type: str | None) -> AccountGroup:
        return {
            "depository": cls.CASH,
            "credit": cls.CREDIT,
            "loan": cls.LOAN,
            "investment": cls.INVESTMENT,
            "brokerage": cls.INVESTMENT,
        }.get((account_type or "").lower(), cls.OTHER)


class TransactionKind(StrEnum):
    """Classificação de cada transação a partir do sinal e da categoria Plaid."""

    EXPENSE = "despesa"  # consumo (saída)
    DEBT_PAYMENT = "pagamento_divida"  # saída para quitar cartão/empréstimo
    TRANSFER_OUT = "transferencia_saida"
    INCOME = "receita"  # entrada classificada como renda
    TRANSFER_IN = "transferencia_entrada"
    REFUND = "estorno"  # entrada em categoria de consumo (devolução)


class Balances(BaseModel):
    available: float | None = None
    current: float | None = None
    limit: float | None = None
    currency: str | None = None


class Account(BaseModel):
    account_id: str
    name: str
    official_name: str | None = None
    mask: str | None = None
    type: str
    subtype: str | None = None
    group: AccountGroup
    balances: Balances

    @classmethod
    def from_plaid(cls, raw: dict) -> Account:
        bal = raw.get("balances") or {}
        return cls(
            account_id=raw["account_id"],
            name=raw.get("name") or raw.get("official_name") or "Conta",
            official_name=raw.get("official_name"),
            mask=raw.get("mask"),
            type=raw.get("type") or "other",
            subtype=raw.get("subtype"),
            group=AccountGroup.from_plaid_type(raw.get("type")),
            balances=Balances(
                available=bal.get("available"),
                current=bal.get("current"),
                limit=bal.get("limit"),
                currency=bal.get("iso_currency_code") or bal.get("unofficial_currency_code"),
            ),
        )


class Transaction(BaseModel):
    transaction_id: str
    account_id: str
    date: date
    name: str
    merchant_name: str | None = None
    amount: float = Field(description="Convenção Plaid: > 0 saída, < 0 entrada")
    currency: str | None = None
    category_primary: str | None = None
    category_detailed: str | None = None
    payment_channel: str | None = None
    pending: bool = False

    @classmethod
    def from_plaid(cls, raw: dict) -> Transaction:
        return cls(
            transaction_id=raw["transaction_id"],
            account_id=raw["account_id"],
            date=raw["date"],
            name=raw.get("name") or "",
            merchant_name=raw.get("merchant_name"),
            amount=raw["amount"],
            currency=raw.get("iso_currency_code") or raw.get("unofficial_currency_code"),
            category_primary=raw.get("category_primary"),
            category_detailed=raw.get("category_detailed"),
            payment_channel=raw.get("payment_channel"),
            pending=bool(raw.get("pending")),
        )


class ItemInfo(BaseModel):
    item_id: str | None = None
    institution_id: str | None = None
    institution_name: str | None = None
    products: list[str] = Field(default_factory=list)
