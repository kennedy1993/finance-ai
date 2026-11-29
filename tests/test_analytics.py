"""Testes dos cálculos financeiros com Pandas (valores conferidos à mão)."""

from datetime import date

import pandas as pd
import pytest

from services import analytics_service as an
from services.transaction_service import filter_frame


@pytest.fixture
def nov(frame):
    return filter_frame(frame, start=date(2026, 11, 1), end=date(2026, 11, 30))


def test_period_totals_separate_consumption_from_debt_and_transfers(nov):
    totals = an.period_totals(nov)
    assert totals["despesa"] == {"USD": 532.0}  # 5 + 7 + 20 + 500
    assert totals["pagamento_divida"] == {"USD": 300.0}
    assert totals["transferencia_saida"] == {"USD": 50.0}
    assert totals["receita"] == {"USD": 1000.0}
    assert totals["transferencia_entrada"] == {"USD": 300.0}
    assert totals["estorno"] == {"USD": 2.0}


def test_spending_by_category(nov):
    cats = an.spending_by_category(nov)
    assert list(cats["categoria"]) == ["TRAVEL", "TRANSPORTATION", "FOOD_AND_DRINK"]
    assert list(cats["total"]) == [500.0, 20.0, 12.0]
    assert cats["participacao_pct"].sum() == pytest.approx(100, abs=0.05)
    assert cats.iloc[0]["participacao_pct"] == pytest.approx(93.98, abs=0.01)  # 500/532


def test_top_merchants(nov):
    m = an.top_merchants(nov, n=2)
    assert list(m["estabelecimento"]) == ["United Airlines", "Uber"]
    starbucks = an.top_merchants(nov).set_index("estabelecimento").loc["Starbucks"]
    assert starbucks["quantidade"] == 2
    assert starbucks["ticket_medio"] == 6.0


def test_spending_over_time_weekly_starts_on_monday(nov):
    weekly = an.spending_over_time(nov, "W")
    assert [d.date() for d in weekly["periodo"]] == [
        date(2026, 11, 2),
        date(2026, 11, 9),
        date(2026, 11, 16),
    ]
    assert list(weekly["total"]) == [12.0, 20.0, 500.0]


def test_spending_over_time_monthly(frame):
    monthly = an.spending_over_time(frame, "M")
    assert [d.strftime("%Y-%m") for d in monthly["periodo"]] == ["2026-10", "2026-11"]
    assert list(monthly["total"]) == [12.0, 532.0]


def test_invalid_frequency(frame):
    with pytest.raises(ValueError):
        an.spending_over_time(frame, "Y")


def test_top_expenses_only_consumption(nov):
    top = an.top_expenses(nov, n=3)
    assert list(top["descricao"]) == ["United Airlines", "Uber", "Starbucks"]
    assert "CREDIT CARD PAYMENT" not in set(an.top_expenses(nov, n=50)["descricao"])


def test_spending_by_account(nov):
    by_acc = an.spending_by_account(nov).set_index("conta")
    assert by_acc.loc["Checking", "total"] == 520.0
    assert by_acc.loc["Credit Card", "total"] == 12.0


def test_spending_by_weekday(nov):
    wd = an.spending_by_weekday(nov).set_index("dia_semana")
    # Nov/2026 começa num domingo: terças = 03/11 (5) + 10/11 (20) + 17/11 (500).
    assert wd.loc["terça", "total"] == 525.0
    assert wd.loc["quarta", "total"] == 7.0  # 04/11


def test_spending_patterns_summary(frame):
    p = an.spending_patterns(frame)
    usd = p["por_moeda"]["USD"]
    assert p["periodo"] == {"inicio": "2026-10-06", "fim": "2026-11-17"}
    assert usd["total_gastos"] == 544.0
    assert usd["categorias_top3"][0]["categoria"] == "TRAVEL"
    assert usd["semana_pico"] == {"inicio": "2026-11-16", "fim": "2026-11-22", "total": 500.0}
    # Janelas explícitas, relativas à última despesa (17/11).
    assert usd["janela_recente"] == {"inicio": "2026-10-19", "fim": "2026-11-17", "total": 532.0}
    assert usd["janela_anterior"] == {"inicio": "2026-09-19", "fim": "2026-10-18", "total": 12.0}


def test_ties_are_deterministic_and_reported():
    from models.financial import Transaction
    from services.transaction_service import transactions_frame
    from tests.conftest import tx

    raw = [
        tx("a", "chk", "2026-11-01", "KFC", 500.0, "FOOD_AND_DRINK", "KFC"),
        tx("b", "chk", "2026-11-03", "United", 500.0, "TRAVEL", "United"),
        tx("c", "chk", "2026-11-02", "Tectra", 500.0, "RENT_AND_UTILITIES", "Tectra"),
        tx("d", "chk", "2026-11-04", "Uber", 6.0, "TRANSPORTATION", "Uber"),
    ]
    df = transactions_frame([Transaction.from_plaid(r) for r in raw])
    for _ in range(3):  # sempre a mesma ordem: valor desc, data desc
        assert list(an.top_expenses(df, 2)["descricao"]) == ["United", "Tectra"]
    assert an.expense_ties_left_out(df, 2) == 1  # KFC também tem 500
    assert an.expense_ties_left_out(df, 3) == 0
    assert an.expense_tied_left_out(df, 2) == ["KFC (01/11/2026)"]
    merchants = an.top_merchants(df, 10)
    assert an.tied_names_left_out(merchants, "total", "estabelecimento", 1) == ["Tectra", "United"]
    assert list(an.top_merchants(df, 3)["estabelecimento"]) == ["KFC", "Tectra", "United"]


def test_spending_by_subcategory():
    from models.financial import Transaction
    from services.transaction_service import transactions_frame
    from tests.conftest import tx

    raw = [
        dict(tx("a", "chk", "2026-11-01", "KFC", 30.0, "FOOD_AND_DRINK"), category_detailed=None),
        tx("b", "chk", "2026-11-02", "Bistrô", 70.0, "FOOD_AND_DRINK"),
    ]
    raw[0]["category_detailed"] = "FOOD_AND_DRINK_FAST_FOOD"
    raw[1]["category_detailed"] = "FOOD_AND_DRINK_RESTAURANT"
    df = transactions_frame([Transaction.from_plaid(r) for r in raw])
    sub = an.spending_by_subcategory(df, "food_and_drink")
    assert list(sub["subcategoria"]) == ["FOOD_AND_DRINK_RESTAURANT", "FOOD_AND_DRINK_FAST_FOOD"]
    assert list(sub["participacao_pct"]) == [70.0, 30.0]
    assert an.spending_by_subcategory(df, "TRAVEL").empty


def test_empty_frames_do_not_break(frame):
    empty = frame.iloc[0:0]
    assert an.period_totals(empty) == {}
    assert an.spending_by_category(empty).empty
    assert an.top_merchants(empty).empty
    assert an.spending_over_time(empty).empty
    assert an.spending_patterns(empty)["disponivel"] is False
    assert isinstance(an.top_expenses(empty), pd.DataFrame)
