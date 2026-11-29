"""Testes dos serviços de contas e transações (semântica Plaid)."""

from datetime import date

import pytest

from models.financial import AccountGroup, TransactionKind
from services.account_service import AccountService, summarize_balances
from services.data_source import DataUnavailableError, MCPFinanceDataSource
from services.transaction_service import classify, filter_frame
from tests.conftest import FakeSource


# ------------------------------------------------------------------ contas
def test_account_groups(accounts):
    groups = {a.account_id: a.group for a in accounts}
    assert groups == {
        "chk": AccountGroup.CASH,
        "sav": AccountGroup.CASH,
        "cd": AccountGroup.CASH,
        "cc": AccountGroup.CREDIT,
        "loan": AccountGroup.LOAN,
        "ira": AccountGroup.INVESTMENT,
    }


def test_cash_balance_excludes_debt_and_credit_limit(accounts):
    s = summarize_balances(accounts)
    # Saldo em contas: só depository (110 + 210 + 1000).
    assert s.cash_current == {"USD": 1320.0}
    # Disponível: 100 + 200; o CD não informa `available`.
    assert s.cash_available == {"USD": 300.0}
    assert s.cash_accounts_without_available == 1


def test_credit_card_current_is_debt_and_available_is_limit(accounts):
    s = summarize_balances(accounts)
    assert s.credit_debt == {"USD": 410.0}  # dívida, nunca somada ao saldo
    assert s.credit_available == {"USD": 1590.0}  # limite livre, não dinheiro
    assert s.loan_debt == {"USD": 65262.0}
    assert s.investments == {"USD": 320.76}


def test_balances_never_mix_currencies():
    src = FakeSource(
        accounts=[
            FakeSource().data["get_balances"]["accounts"][0],
            {
                "account_id": "br",
                "name": "Conta BR",
                "type": "depository",
                "balances": {"available": 50.0, "current": 60.0, "iso_currency_code": "BRL"},
            },
        ]
    )
    s = AccountService(src).get_balance_summary()
    assert s.cash_current == {"USD": 110.0, "BRL": 60.0}


def test_item_info(source):
    info = AccountService(source).get_item_info()
    assert info.institution_name == "First Platypus Bank"
    assert info.products == ["transactions"]


# -------------------------------------------------------------- transações
@pytest.mark.parametrize(
    ("amount", "category", "expected"),
    [
        (5.0, "FOOD_AND_DRINK", TransactionKind.EXPENSE),  # positivo = saída
        (300.0, "LOAN_PAYMENTS", TransactionKind.DEBT_PAYMENT),
        (50.0, "TRANSFER_OUT", TransactionKind.TRANSFER_OUT),
        (10.0, None, TransactionKind.EXPENSE),
        (-1000.0, "INCOME", TransactionKind.INCOME),  # negativo = entrada
        (-300.0, "LOAN_PAYMENTS", TransactionKind.TRANSFER_IN),  # pagamento recebido no cartão
        (-20.0, "TRANSFER_IN", TransactionKind.TRANSFER_IN),
        (-2.0, "FOOD_AND_DRINK", TransactionKind.REFUND),
    ],
)
def test_classify_respects_plaid_sign_convention(amount, category, expected):
    assert classify(amount, category) is expected


def test_frame_values_are_positive_and_keep_original_sign(frame):
    assert (frame["valor"] > 0).all()
    payroll = frame[frame["transaction_id"] == "t8"].iloc[0]
    assert payroll["valor"] == 1000.0
    assert payroll["valor_plaid"] == -1000.0
    assert payroll["tipo"] == "receita"


def test_frame_has_account_names_and_is_sorted(frame):
    assert frame.iloc[0]["transaction_id"] == "t9"  # mais recente primeiro
    assert set(frame["conta"]) == {"Checking", "Credit Card"}


def test_filter_by_period_kind_and_category(frame):
    nov = filter_frame(frame, start=date(2026, 11, 1), end=date(2026, 11, 30))
    assert len(nov) == 9
    food = filter_frame(nov, kinds=["despesa"], categories=["food_and_drink"])
    assert list(food["transaction_id"]) == ["t2", "t1"]


def test_mcp_source_wraps_errors():
    class BrokenManager:
        def call_tool(self, *a, **k):
            from mcp_layer.client_manager import MCPError

            raise MCPError("Servidor MCP 'finance-data' indisponível.")

    with pytest.raises(DataUnavailableError, match="indisponível"):
        MCPFinanceDataSource(BrokenManager()).fetch("get_balances")
