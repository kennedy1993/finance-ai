"""Formatação para o padrão brasileiro (pt-BR).

Usado pela interface e pelo agente: moeda sempre explícita, datas DD/MM/AAAA,
categorias Plaid traduzidas. Não depende do locale do sistema operacional.
"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

CURRENCY_SYMBOLS = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£", "CAD": "C$"}

# Categorias primárias do "personal_finance_category" da Plaid.
CATEGORY_LABELS = {
    "INCOME": "Renda",
    "TRANSFER_IN": "Transferência recebida",
    "TRANSFER_OUT": "Transferência enviada",
    "LOAN_PAYMENTS": "Pagamento de empréstimos/cartão",
    "LOAN_DISBURSEMENTS": "Liberação de empréstimo",
    "BANK_FEES": "Tarifas bancárias",
    "ENTERTAINMENT": "Entretenimento",
    "FOOD_AND_DRINK": "Alimentação",
    "GENERAL_MERCHANDISE": "Compras em geral",
    "HOME_IMPROVEMENT": "Casa e reformas",
    "MEDICAL": "Saúde",
    "PERSONAL_CARE": "Cuidados pessoais",
    "GENERAL_SERVICES": "Serviços",
    "GOVERNMENT_AND_NON_PROFIT": "Governo e doações",
    "TRANSPORTATION": "Transporte",
    "TRAVEL": "Viagens",
    "RENT_AND_UTILITIES": "Aluguel e contas da casa",
    "OTHER": "Outros",
    "SEM_CATEGORIA": "Sem categoria",
}

KIND_LABELS = {
    "despesa": "Despesa",
    "pagamento_divida": "Pagamento de dívida",
    "transferencia_saida": "Transferência enviada",
    "receita": "Receita",
    "transferencia_entrada": "Transferência recebida",
    "estorno": "Estorno",
}

GROUP_LABELS = {
    "conta": "Conta bancária",
    "cartao": "Cartão de crédito",
    "emprestimo": "Empréstimo",
    "investimento": "Investimento",
    "outro": "Outro",
}


def format_number(value: float, decimals: int = 2) -> str:
    """1234567.891 -> '1.234.567,89'."""
    text = f"{abs(value):,.{decimals}f}"
    text = text.replace(",", "§").replace(".", ",").replace("§", ".")
    return f"-{text}" if value < 0 else text


def format_money(value: float | None, currency: str | None) -> str:
    """Valor com moeda explícita: format_money(1234.5, 'USD') -> 'US$ 1.234,50'."""
    if value is None:
        return "—"
    code = (currency or "").upper()
    symbol = CURRENCY_SYMBOLS.get(code, code or "")
    body = format_number(abs(value))
    sign = "-" if value < 0 else ""
    return f"{sign}{symbol} {body}".strip()


def format_money_map(values: dict[str, float]) -> str:
    """{'USD': 10, 'BRL': 5} -> 'R$ 5,00 + US$ 10,00' (sem conversão entre moedas)."""
    if not values:
        return "—"
    return " + ".join(format_money(v, c) for c, v in sorted(values.items()))


def format_date(value: date | datetime | pd.Timestamp | str | None) -> str:
    """Data no formato DD/MM/AAAA."""
    if value is None or value == "":
        return "—"
    if isinstance(value, str):
        value = pd.Timestamp(value)
    return value.strftime("%d/%m/%Y")


def format_percent(value: float | None, decimals: int = 1) -> str:
    return "—" if value is None else f"{format_number(value, decimals)}%"


SUBCATEGORY_LABELS = {
    "FOOD_AND_DRINK_RESTAURANT": "Restaurantes",
    "FOOD_AND_DRINK_FAST_FOOD": "Fast food",
    "FOOD_AND_DRINK_COFFEE": "Cafeterias",
    "FOOD_AND_DRINK_GROCERIES": "Supermercado",
    "FOOD_AND_DRINK_BEER_WINE_AND_LIQUOR": "Bebidas alcoólicas",
    "FOOD_AND_DRINK_VENDING_MACHINES": "Máquinas automáticas",
    "FOOD_AND_DRINK_OTHER_FOOD_AND_DRINK": "Outros (alimentação)",
    "TRANSPORTATION_TAXIS_AND_RIDE_SHARES": "Táxi e aplicativos",
    "TRANSPORTATION_BIKES_AND_SCOOTERS": "Bicicletas e patinetes",
    "TRANSPORTATION_GAS": "Combustível",
    "TRANSPORTATION_PUBLIC_TRANSIT": "Transporte público",
    "TRANSPORTATION_PARKING": "Estacionamento",
    "TRAVEL_FLIGHTS": "Passagens aéreas",
    "TRAVEL_LODGING": "Hospedagem",
    "RENT_AND_UTILITIES_INTERNET_AND_CABLE": "Internet e TV",
    "PERSONAL_CARE_GYMS_AND_FITNESS_CENTERS": "Academias",
    "GENERAL_MERCHANDISE_GIFTS_AND_NOVELTIES": "Presentes e novidades",
}


def subcategory_label(code: str | None) -> str:
    """Subcategoria Plaid traduzida; sem tradução, remove o prefixo da categoria."""
    if not code:
        return CATEGORY_LABELS["SEM_CATEGORIA"]
    code = code.upper()
    if code in SUBCATEGORY_LABELS:
        return SUBCATEGORY_LABELS[code]
    for primary in CATEGORY_LABELS:
        if code.startswith(primary + "_"):
            code = code[len(primary) + 1 :]
            break
    return code.replace("_", " ").capitalize()


def category_label(code: str | None) -> str:
    if not code:
        return CATEGORY_LABELS["SEM_CATEGORIA"]
    return CATEGORY_LABELS.get(code.upper(), code.replace("_", " ").capitalize())
