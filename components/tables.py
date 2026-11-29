"""Tabelas prontas para exibição (rótulos e valores em pt-BR)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from utils.formatters import (
    KIND_LABELS,
    category_label,
    format_date,
    format_money,
    subcategory_label,
)


def escape_markdown_money(text: str) -> str:
    """Escapa `$` para o Markdown do Streamlit não interpretar "US$ 1 ... US$ 2" como LaTeX."""
    return text.replace("$", r"\$")


def transactions_display(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Data": df["data"].map(format_date),
            "Descrição": df["descricao"],
            "Estabelecimento": df["estabelecimento"],
            "Categoria": df["categoria"].map(category_label),
            "Subcategoria": df["subcategoria"].map(subcategory_label),
            "Tipo": df["tipo"].map(KIND_LABELS),
            "Valor": [format_money(v, c) for v, c in zip(df["valor"], df["moeda"], strict=True)],
            "Conta": df["conta"],
            "Pendente": df["pendente"].map({True: "Sim", False: "Não"}),
        }
    )


def show_table(df: pd.DataFrame, *, alt: str, height: int | str = "auto") -> None:
    st.dataframe(df, hide_index=True, alt=alt, height=height)
