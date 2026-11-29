"""Dados de teste no formato do MCP `finance-data` (valores escolhidos para conta à mão)."""

import pytest

from services.account_service import AccountService
from services.transaction_service import TransactionService


def acc(account_id, name, type_, subtype, available, current, limit=None, currency="USD"):
    return {
        "account_id": account_id,
        "name": name,
        "mask": "0000",
        "type": type_,
        "subtype": subtype,
        "balances": {
            "available": available,
            "current": current,
            "limit": limit,
            "iso_currency_code": currency,
        },
    }


ACCOUNTS = [
    acc("chk", "Checking", "depository", "checking", 100.0, 110.0),
    acc("sav", "Saving", "depository", "savings", 200.0, 210.0),
    acc("cd", "CD", "depository", "cd", None, 1000.0),
    acc("cc", "Credit Card", "credit", "credit card", 1590.0, 410.0, 2000.0),
    acc("loan", "Student Loan", "loan", "student", None, 65262.0),
    acc("ira", "IRA", "investment", "ira", None, 320.76),
]


def tx(tid, account, day, name, amount, category, merchant=None):
    return {
        "transaction_id": tid,
        "account_id": account,
        "date": day,
        "name": name,
        "merchant_name": merchant,
        "amount": amount,
        "iso_currency_code": "USD",
        "category_primary": category,
        "category_detailed": None,
        "pending": False,
    }


TRANSACTIONS = [
    tx("t1", "cc", "2026-11-03", "Starbucks", 5.0, "FOOD_AND_DRINK", "Starbucks"),
    tx("t2", "cc", "2026-11-04", "Starbucks", 7.0, "FOOD_AND_DRINK", "Starbucks"),
    tx("t3", "chk", "2026-11-10", "Uber", 20.0, "TRANSPORTATION", "Uber"),
    tx("t4", "chk", "2026-11-17", "United Airlines", 500.0, "TRAVEL", "United Airlines"),
    tx("t5", "chk", "2026-11-18", "CREDIT CARD PAYMENT", 300.0, "LOAN_PAYMENTS"),
    tx("t6", "cc", "2026-11-18", "PAYMENT THANK YOU", -300.0, "LOAN_PAYMENTS"),
    tx("t7", "chk", "2026-11-19", "Transfer to savings", 50.0, "TRANSFER_OUT"),
    tx("t8", "chk", "2026-11-20", "Payroll", -1000.0, "INCOME"),
    tx("t9", "cc", "2026-11-21", "Refund Starbucks", -2.0, "FOOD_AND_DRINK", "Starbucks"),
    tx("t10", "chk", "2026-10-06", "McDonalds", 12.0, "FOOD_AND_DRINK", "McDonald's"),
]


class FakeSource:
    def __init__(self, accounts=ACCOUNTS, transactions=TRANSACTIONS):
        self.data = {
            "get_balances": {"accounts": accounts},
            "get_accounts": {"accounts": accounts},
            "get_transactions": {"transactions": transactions},
            "get_item_info": {
                "item_id": "item-1",
                "institution": {"institution_id": "ins_109508", "name": "First Platypus Bank"},
                "products": ["transactions"],
            },
        }

    def fetch(self, tool):
        return self.data[tool]


@pytest.fixture
def source():
    return FakeSource()


@pytest.fixture
def accounts(source):
    return AccountService(source).get_accounts()


@pytest.fixture
def frame(source, accounts):
    return TransactionService(source).get_frame(accounts)
