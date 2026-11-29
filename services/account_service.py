"""Serviço de contas: instituição, contas e consolidação de saldos.

Regra central: saldos de naturezas diferentes NUNCA são somados entre si.
- Saldo em contas  -> só contas `depository` (dinheiro do usuário).
- Dívidas          -> `current` de cartões (fatura/saldo devedor) e empréstimos.
- Limite disponível-> `available` de cartões/linhas de crédito (crédito, não dinheiro).
- Investimentos    -> `current` de contas de investimento.
Todos os totais são agrupados por moeda; não há conversão.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from models.financial import Account, AccountGroup, ItemInfo
from services.data_source import FinanceDataSource

PLAID_SOURCE = "Plaid Sandbox via MCP finance-data"


@dataclass
class BalanceSummary:
    cash_current: dict[str, float] = field(default_factory=dict)
    cash_available: dict[str, float] = field(default_factory=dict)
    cash_accounts_without_available: int = 0
    credit_debt: dict[str, float] = field(default_factory=dict)
    credit_available: dict[str, float] = field(default_factory=dict)
    loan_debt: dict[str, float] = field(default_factory=dict)
    investments: dict[str, float] = field(default_factory=dict)
    accounts_by_group: dict[str, int] = field(default_factory=dict)
    total_accounts: int = 0
    source: str = PLAID_SOURCE


def _add(target: dict[str, float], currency: str | None, value: float | None) -> None:
    if value is None:
        return
    key = currency or "N/D"
    target[key] = round(target.get(key, 0.0) + value, 2)


def summarize_balances(accounts: list[Account]) -> BalanceSummary:
    s = BalanceSummary(total_accounts=len(accounts))
    groups: dict[str, int] = defaultdict(int)
    for acc in accounts:
        b = acc.balances
        groups[acc.group.value] += 1
        if acc.group is AccountGroup.CASH:
            _add(s.cash_current, b.currency, b.current)
            if b.available is None:
                s.cash_accounts_without_available += 1
            else:
                _add(s.cash_available, b.currency, b.available)
        elif acc.group is AccountGroup.CREDIT:
            _add(s.credit_debt, b.currency, b.current)
            _add(s.credit_available, b.currency, b.available)
        elif acc.group is AccountGroup.LOAN:
            _add(s.loan_debt, b.currency, b.current)
        elif acc.group is AccountGroup.INVESTMENT:
            _add(s.investments, b.currency, b.current)
    s.accounts_by_group = dict(groups)
    return s


def accounts_frame(accounts: list[Account]) -> pd.DataFrame:
    """Tabela de contas com o significado de cada saldo explícito."""
    rows = []
    for a in accounts:
        rows.append(
            {
                "account_id": a.account_id,
                "conta": a.name,
                "final": a.mask,
                "grupo": a.group.value,
                "tipo": a.type,
                "subtipo": a.subtype,
                "moeda": a.balances.currency,
                "saldo_atual": a.balances.current,
                "saldo_disponivel": a.balances.available,
                "limite": a.balances.limit,
            }
        )
    return pd.DataFrame(rows)


class AccountService:
    def __init__(self, source: FinanceDataSource) -> None:
        self._source = source

    def get_item_info(self) -> ItemInfo:
        raw = self._source.fetch("get_item_info")
        inst = raw.get("institution") or {}
        return ItemInfo(
            item_id=raw.get("item_id"),
            institution_id=inst.get("institution_id"),
            institution_name=inst.get("name"),
            products=raw.get("products") or [],
        )

    def get_accounts(self) -> list[Account]:
        """Contas com saldos em tempo real (/accounts/balance/get)."""
        raw = self._source.fetch("get_balances")
        return [Account.from_plaid(a) for a in raw.get("accounts", [])]

    def get_balance_summary(self) -> BalanceSummary:
        return summarize_balances(self.get_accounts())
