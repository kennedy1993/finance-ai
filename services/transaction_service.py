"""Serviço de transações: obtenção, classificação e filtragem.

Convenção de sinal (Plaid): amount > 0 = saída de dinheiro; amount < 0 = entrada.
O DataFrame produzido aqui já traz a coluna `valor` sempre POSITIVA e a coluna
`tipo` com a classificação, para que nenhuma camada acima precise reinterpretar sinais.

Classificação (decisão aprovada na Etapa 3):
- Saída + LOAN_PAYMENTS          -> pagamento de dívida (não é consumo)
- Saída + TRANSFER_OUT           -> transferência de saída (não é consumo)
- Demais saídas                  -> despesa (consumo)
- Entrada + INCOME               -> receita
- Entrada + TRANSFER_IN/LOAN_PAYMENTS/TRANSFER_OUT -> transferência de entrada
- Demais entradas                -> estorno (devolução em categoria de consumo)
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from models.financial import Account, Transaction, TransactionKind
from services.data_source import FinanceDataSource

COLUMNS = [
    "transaction_id",
    "data",
    "descricao",
    "estabelecimento",
    "categoria",
    "subcategoria",
    "valor",
    "valor_plaid",
    "moeda",
    "tipo",
    "account_id",
    "conta",
    "pendente",
]
_INFLOW_TRANSFER_CATEGORIES = {"TRANSFER_IN", "LOAN_PAYMENTS", "TRANSFER_OUT"}


def classify(amount: float, category: str | None) -> TransactionKind:
    cat = (category or "").upper()
    if amount > 0:
        if cat == "LOAN_PAYMENTS":
            return TransactionKind.DEBT_PAYMENT
        if cat == "TRANSFER_OUT":
            return TransactionKind.TRANSFER_OUT
        return TransactionKind.EXPENSE
    if cat == "INCOME":
        return TransactionKind.INCOME
    if cat in _INFLOW_TRANSFER_CATEGORIES:
        return TransactionKind.TRANSFER_IN
    return TransactionKind.REFUND


def transactions_frame(
    transactions: list[Transaction], accounts: list[Account] | None = None
) -> pd.DataFrame:
    names = {a.account_id: a.name for a in accounts or []}
    rows = [
        {
            "transaction_id": t.transaction_id,
            "data": pd.Timestamp(t.date),
            "descricao": t.name,
            "estabelecimento": t.merchant_name or t.name,
            "categoria": t.category_primary or "SEM_CATEGORIA",
            "subcategoria": t.category_detailed,
            "valor": abs(t.amount),
            "valor_plaid": t.amount,
            "moeda": t.currency or "N/D",
            "tipo": classify(t.amount, t.category_primary).value,
            "account_id": t.account_id,
            "conta": names.get(t.account_id, t.account_id),
            "pendente": t.pending,
        }
        for t in transactions
        if t.amount != 0
    ]
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df.sort_values("data", ascending=False, kind="stable").reset_index(drop=True)


def filter_frame(
    df: pd.DataFrame,
    start: date | None = None,
    end: date | None = None,
    kinds: list[str] | None = None,
    categories: list[str] | None = None,
    account_ids: list[str] | None = None,
) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    if start is not None:
        mask &= df["data"] >= pd.Timestamp(start)
    if end is not None:
        mask &= df["data"] <= pd.Timestamp(end)
    if kinds:
        mask &= df["tipo"].isin(kinds)
    if categories:
        mask &= df["categoria"].isin([c.upper() for c in categories])
    if account_ids:
        mask &= df["account_id"].isin(account_ids)
    return df[mask].reset_index(drop=True)


class TransactionService:
    def __init__(self, source: FinanceDataSource) -> None:
        self._source = source
        # False quando a Plaid ainda não terminou de carregar o histórico do Item.
        self.last_complete: bool = True

    def get_transactions(self) -> list[Transaction]:
        raw = self._source.fetch("get_transactions")
        self.last_complete = bool(raw.get("complete", True))
        return [Transaction.from_plaid(t) for t in raw.get("transactions", [])]

    def get_frame(self, accounts: list[Account] | None = None) -> pd.DataFrame:
        return transactions_frame(self.get_transactions(), accounts)
