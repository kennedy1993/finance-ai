"""Testes de formatação pt-BR e validação de parâmetros."""

from datetime import date

import pytest
from pydantic import ValidationError

from utils.formatters import (
    category_label,
    format_date,
    format_money,
    format_money_map,
    format_number,
    format_percent,
)
from utils.validators import PeriodFilter, TopN, TransactionQuery


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, "0,00"), (1234.5, "1.234,50"), (1234567.891, "1.234.567,89"), (-10, "-10,00")],
)
def test_format_number(value, expected):
    assert format_number(value) == expected


def test_format_money_always_shows_currency():
    assert format_money(1234.5, "USD") == "US$ 1.234,50"
    assert format_money(-20, "BRL") == "-R$ 20,00"
    assert format_money(5, "JPY") == "JPY 5,00"
    assert format_money(None, "USD") == "—"


def test_format_money_map_does_not_convert():
    assert format_money_map({"USD": 10, "BRL": 5}) == "R$ 5,00 + US$ 10,00"
    assert format_money_map({}) == "—"


def test_format_date_brazilian():
    assert format_date(date(2026, 11, 5)) == "05/11/2026"
    assert format_date("2026-01-31") == "31/01/2026"
    assert format_date(None) == "—"


def test_format_percent_and_categories():
    assert format_percent(93.984) == "94,0%"
    assert category_label("FOOD_AND_DRINK") == "Alimentação"
    assert category_label(None) == "Sem categoria"
    assert category_label("NEW_THING") == "New thing"


def test_subcategory_label():
    from utils.formatters import subcategory_label

    assert subcategory_label("FOOD_AND_DRINK_RESTAURANT") == "Restaurantes"
    assert subcategory_label("TRAVEL_CRUISES") == "Cruises"  # sem tradução: tira o prefixo
    assert subcategory_label(None) == "Sem categoria"


def test_period_validation():
    with pytest.raises(ValidationError):
        PeriodFilter(start=date(2026, 12, 1), end=date(2026, 11, 1))
    with pytest.raises(ValidationError):
        PeriodFilter(start=date(2020, 1, 1), end=date(2026, 1, 1))
    assert PeriodFilter(start="2026-11-01", end="2026-11-30").start == date(2026, 11, 1)


def test_tool_arguments_are_strict():
    with pytest.raises(ValidationError):
        TopN(n=0)
    with pytest.raises(ValidationError):
        TopN(n=5, extra="x")  # argumentos inventados são rejeitados
    with pytest.raises(ValidationError):
        TransactionQuery(category="CASSINO")
    assert TransactionQuery(category="food and drink").category == "FOOD_AND_DRINK"
