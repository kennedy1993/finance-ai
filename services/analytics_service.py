"""Análises financeiras com Pandas (funções puras).

Entrada: o DataFrame de `transaction_service.transactions_frame` (já filtrado pelo
período desejado). Saída: DataFrames/dicionários prontos para tabela, gráfico ou
para o agente de IA. Sem MCP, sem Streamlit — tudo testável isoladamente.

"Gastos" = transações do tipo `despesa` (consumo). Pagamentos de dívida e
transferências são reportados à parte. Valores são sempre agrupados por moeda.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from models.financial import TransactionKind

EXPENSE = TransactionKind.EXPENSE.value
WEEKDAYS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def expenses(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["tipo"] == EXPENSE]


def _share(frame: pd.DataFrame) -> pd.Series:
    """Participação (%) de cada linha no total da sua moeda."""
    totals = frame.groupby("moeda")["total"].transform("sum")
    return (frame["total"] / totals * 100).round(2)


# --------------------------------------------------------------------------- #
# Totais do período
# --------------------------------------------------------------------------- #
def period_totals(df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """{tipo: {moeda: total}} para todos os tipos presentes."""
    if df.empty:
        return {}
    grouped = df.groupby(["tipo", "moeda"])["valor"].sum().round(2)
    result: dict[str, dict[str, float]] = {}
    for (kind, currency), value in grouped.items():
        result.setdefault(kind, {})[currency] = float(value)
    return result


def totals_by_kind(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["tipo", "moeda", "total", "quantidade"])
    out = (
        df.groupby(["tipo", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
        .sort_values("total", ascending=False)
    )
    out["total"] = out["total"].round(2)
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Padrão 1 — categorias
# --------------------------------------------------------------------------- #
def spending_by_category(df: pd.DataFrame) -> pd.DataFrame:
    exp = expenses(df)
    if exp.empty:
        return pd.DataFrame(
            columns=["categoria", "moeda", "total", "quantidade", "participacao_pct"]
        )
    out = (
        exp.groupby(["categoria", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
    )
    out["total"] = out["total"].round(2)
    out["participacao_pct"] = _share(out)
    return out.sort_values(
        ["total", "categoria"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Padrão 2 — estabelecimentos
# --------------------------------------------------------------------------- #
def top_merchants(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    exp = expenses(df)
    cols = ["estabelecimento", "moeda", "total", "quantidade", "ticket_medio", "participacao_pct"]
    if exp.empty:
        return pd.DataFrame(columns=cols)
    out = (
        exp.groupby(["estabelecimento", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
    )
    out["total"] = out["total"].round(2)
    out["ticket_medio"] = (out["total"] / out["quantidade"]).round(2)
    out["participacao_pct"] = _share(out)
    return (
        out.sort_values(["total", "estabelecimento"], ascending=[False, True], kind="stable")
        .head(n)
        .reset_index(drop=True)[cols]
    )


# --------------------------------------------------------------------------- #
# Padrão 3 — evolução no tempo
# --------------------------------------------------------------------------- #
_FREQ = {"D": "D", "W": "W-SUN", "M": "M"}


def spending_over_time(df: pd.DataFrame, freq: str = "W") -> pd.DataFrame:
    """Gastos por período. freq: 'D' (dia), 'W' (semana, início na segunda), 'M' (mês)."""
    if freq not in _FREQ:
        raise ValueError("freq deve ser 'D', 'W' ou 'M'.")
    exp = expenses(df)
    if exp.empty:
        return pd.DataFrame(columns=["periodo", "moeda", "total", "quantidade"])
    exp = exp.assign(periodo=exp["data"].dt.to_period(_FREQ[freq]).dt.start_time)
    out = (
        exp.groupby(["periodo", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
        .sort_values("periodo")
    )
    out["total"] = out["total"].round(2)
    return out.reset_index(drop=True)


def spending_by_weekday(df: pd.DataFrame) -> pd.DataFrame:
    exp = expenses(df)
    if exp.empty:
        return pd.DataFrame(columns=["dia_semana", "moeda", "total", "quantidade"])
    exp = exp.assign(dia=exp["data"].dt.day_of_week)
    out = (
        exp.groupby(["dia", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
        .sort_values("dia")
    )
    out["dia_semana"] = out["dia"].map(lambda d: WEEKDAYS_PT[d])
    out["total"] = out["total"].round(2)
    return out[["dia_semana", "moeda", "total", "quantidade"]].reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Outras visões
# --------------------------------------------------------------------------- #
def _sorted_expenses(df: pd.DataFrame) -> pd.DataFrame:
    """Maior valor primeiro; empate -> mais recente; depois descrição (determinístico)."""
    return expenses(df).sort_values(
        ["valor", "data", "descricao"], ascending=[False, False, True], kind="stable"
    )


def top_expenses(df: pd.DataFrame, n: int = 5) -> pd.DataFrame:
    cols = ["data", "descricao", "estabelecimento", "categoria", "valor", "moeda", "conta"]
    return _sorted_expenses(df).head(n)[cols].reset_index(drop=True)


def ties_left_out(values: pd.Series, n: int) -> int:
    """Quantos itens FORA do top-n têm o mesmo valor do n-ésimo (empate cortado)."""
    if len(values) <= n or n <= 0:
        return 0
    cut_value = values.iloc[n - 1]
    return int((values.iloc[n:] == cut_value).sum())


def tied_names_left_out(frame: pd.DataFrame, value_col: str, name_col: str, n: int) -> list[str]:
    """NOMES dos itens fora do top-n empatados com o n-ésimo (frame já ordenado).

    Nomes explícitos são mais difíceis de interpretar errado do que um contador.
    """
    frame = frame.reset_index(drop=True)
    if len(frame) <= n or n <= 0:
        return []
    cut_value = frame.loc[n - 1, value_col]
    rest = frame.iloc[n:]
    return [str(v) for v in rest.loc[rest[value_col] == cut_value, name_col]]


def expense_ties_left_out(df: pd.DataFrame, n: int) -> int:
    return ties_left_out(_sorted_expenses(df)["valor"].reset_index(drop=True), n)


def expense_tied_left_out(df: pd.DataFrame, n: int) -> list[str]:
    """Despesas fora do top-n com o mesmo valor da n-ésima, como 'descrição (DD/MM/AAAA)'."""
    ordered = _sorted_expenses(df).reset_index(drop=True)
    labels = ordered.assign(
        rotulo=ordered["descricao"] + " (" + ordered["data"].dt.strftime("%d/%m/%Y") + ")"
    )
    return tied_names_left_out(labels, "valor", "rotulo", n)


def spending_by_subcategory(df: pd.DataFrame, category: str) -> pd.DataFrame:
    """Detalha uma categoria primária pelas subcategorias Plaid (ex.: restaurante x fast food)."""
    exp = expenses(df)
    exp = exp[exp["categoria"] == category.upper()]
    cols = ["subcategoria", "moeda", "total", "quantidade", "participacao_pct"]
    if exp.empty:
        return pd.DataFrame(columns=cols)
    exp = exp.assign(subcategoria=exp["subcategoria"].fillna(f"{category.upper()}_OTHER"))
    out = (
        exp.groupby(["subcategoria", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
    )
    out["total"] = out["total"].round(2)
    out["participacao_pct"] = _share(out)
    return out.sort_values(
        ["total", "subcategoria"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)[cols]


def spending_by_account(df: pd.DataFrame) -> pd.DataFrame:
    exp = expenses(df)
    if exp.empty:
        return pd.DataFrame(columns=["conta", "moeda", "total", "quantidade", "participacao_pct"])
    out = (
        exp.groupby(["conta", "moeda"])
        .agg(total=("valor", "sum"), quantidade=("valor", "size"))
        .reset_index()
    )
    out["total"] = out["total"].round(2)
    out["participacao_pct"] = _share(out)
    return out.sort_values(["total", "conta"], ascending=[False, True], kind="stable").reset_index(
        drop=True
    )


# --------------------------------------------------------------------------- #
# Resumo dos padrões de consumo (fatos calculados, para UI e para o agente)
# --------------------------------------------------------------------------- #
def spending_patterns(df: pd.DataFrame) -> dict[str, Any]:
    exp = expenses(df)
    if exp.empty:
        return {"disponivel": False, "motivo": "Nenhuma despesa no período selecionado."}

    first, last = exp["data"].min(), exp["data"].max()
    cats = spending_by_category(df)
    merchants = top_merchants(df, n=1000)
    weekly = spending_over_time(df, "W")
    weekdays = spending_by_weekday(df)

    per_currency: dict[str, Any] = {}
    for currency in sorted(exp["moeda"].unique()):
        c_cats = cats[cats["moeda"] == currency]
        c_merch = merchants[merchants["moeda"] == currency]
        c_week = weekly[weekly["moeda"] == currency]
        c_wd = weekdays[weekdays["moeda"] == currency]
        c_exp = exp[exp["moeda"] == currency]

        # Tendência: últimos 30 dias x 30 dias anteriores (relativo à última data).
        # As janelas são devolvidas explicitamente para ninguém precisar deduzi-las.
        cutoff, prev_cutoff = last - pd.Timedelta(days=30), last - pd.Timedelta(days=60)
        day = pd.Timedelta(days=1)
        recent = c_exp[c_exp["data"] > cutoff]["valor"].sum()
        previous = c_exp[(c_exp["data"] > prev_cutoff) & (c_exp["data"] <= cutoff)]["valor"].sum()
        variation = round((recent - previous) / previous * 100, 2) if previous else None

        peak = c_week.loc[c_week["total"].idxmax()]
        per_currency[currency] = {
            "total_gastos": round(float(c_exp["valor"].sum()), 2),
            "quantidade": int(len(c_exp)),
            "categorias_top3": c_cats.head(3)[["categoria", "total", "participacao_pct"]].to_dict(
                "records"
            ),
            "estabelecimentos_top3": c_merch.head(3)[
                ["estabelecimento", "total", "quantidade", "participacao_pct"]
            ].to_dict("records"),
            "concentracao_top3_estabelecimentos_pct": round(
                float(c_merch.head(3)["participacao_pct"].sum()), 2
            ),
            # Itens que NÃO estão no top 3, mas têm o mesmo total do 3º colocado.
            "categorias_empatadas_com_a_3a_fora_do_top3": tied_names_left_out(
                c_cats, "total", "categoria", 3
            ),
            "estabelecimentos_empatados_com_o_3o_fora_do_top3": tied_names_left_out(
                c_merch, "total", "estabelecimento", 3
            ),
            "media_semanal": round(float(c_week["total"].mean()), 2),
            "semana_pico": {
                "inicio": peak["periodo"].date().isoformat(),
                "fim": (peak["periodo"] + pd.Timedelta(days=6)).date().isoformat(),
                "total": peak["total"],
            },
            "dia_semana_maior_gasto": c_wd.loc[c_wd["total"].idxmax(), "dia_semana"],
            "janela_recente": {
                "inicio": (cutoff + day).date().isoformat(),
                "fim": last.date().isoformat(),
                "total": round(float(recent), 2),
            },
            "janela_anterior": {
                "inicio": (prev_cutoff + day).date().isoformat(),
                "fim": cutoff.date().isoformat(),
                "total": round(float(previous), 2),
            },
            "variacao_pct": variation,
        }

    return {
        "disponivel": True,
        "periodo": {"inicio": first.date().isoformat(), "fim": last.date().isoformat()},
        "por_moeda": per_currency,
    }
