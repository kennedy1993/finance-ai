"""Evidências da Etapa 4: serviços e análises sobre os dados reais (Plaid Sandbox via MCP).

Uso:  uv run python scripts/stage4_evidence.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import get_settings  # noqa: E402
from mcp_layer.bootstrap import start_mcp  # noqa: E402
from services import analytics_service as an  # noqa: E402
from services.account_service import AccountService  # noqa: E402
from services.data_source import MCPFinanceDataSource  # noqa: E402
from services.transaction_service import TransactionService  # noqa: E402
from utils.formatters import (  # noqa: E402
    KIND_LABELS,
    category_label,
    format_date,
    format_money,
    format_money_map,
)


def main() -> None:
    runtime = start_mcp(get_settings())
    try:
        if not runtime.finance_data_ready:
            print("finance-data indisponível:", runtime.errors)
            return
        source = MCPFinanceDataSource(runtime.manager)
        accounts = AccountService(source).get_accounts()
        s = AccountService(source).get_balance_summary()
        df = TransactionService(source).get_frame(accounts)

        print("== Saldos (agrupados por natureza; nunca somados entre si) ==")
        print(f"Contas por grupo: {s.accounts_by_group} (total {s.total_accounts})")
        print(f"Saldo atual em contas:      {format_money_map(s.cash_current)}")
        print(
            f"Saldo disponível em contas: {format_money_map(s.cash_available)} "
            f"({s.cash_accounts_without_available} conta(s) sem 'available')"
        )
        print(f"Dívida de cartões:          {format_money_map(s.credit_debt)}")
        print(f"Limite livre nos cartões:   {format_money_map(s.credit_available)}")
        print(f"Saldo devedor empréstimos:  {format_money_map(s.loan_debt)}")
        print(f"Investimentos:              {format_money_map(s.investments)}")

        print("\n== Totais por tipo (todo o período) ==")
        for row in an.totals_by_kind(df).itertuples():
            print(
                f"{KIND_LABELS[row.tipo]:24} {format_money(row.total, row.moeda):>14}"
                f"  ({row.quantidade} transações)"
            )

        print("\n== Padrão 1: categorias (só consumo) ==")
        for r in an.spending_by_category(df).head(5).itertuples():
            print(
                f"{category_label(r.categoria):26} {format_money(r.total, r.moeda):>12}"
                f"  {r.participacao_pct:5.1f}%"
            )

        print("\n== Padrão 2: estabelecimentos ==")
        for r in an.top_merchants(df, 5).itertuples():
            print(
                f"{r.estabelecimento[:26]:26} {format_money(r.total, r.moeda):>12}"
                f"  {r.quantidade}x  {r.participacao_pct:5.1f}%"
            )

        print("\n== Padrão 3: evolução mensal ==")
        for r in an.spending_over_time(df, "M").itertuples():
            print(f"{r.periodo:%m/%Y}  {format_money(r.total, r.moeda):>12}  ({r.quantidade})")

        print("\n== 3 maiores despesas ==")
        for r in an.top_expenses(df, 3).itertuples():
            print(f"{format_date(r.data)}  {format_money(r.valor, r.moeda):>12}  {r.descricao}")

        p = an.spending_patterns(df)
        usd = p["por_moeda"]["USD"]
        print("\n== Resumo de padrões (fatos para o agente) ==")
        print(
            f"Período {format_date(p['periodo']['inicio'])} a {format_date(p['periodo']['fim'])}; "
            f"média semanal {format_money(usd['media_semanal'], 'USD')}; "
            f"dia com mais gastos: {usd['dia_semana_maior_gasto']}; "
            f"top-3 estabelecimentos = {usd['concentracao_top3_estabelecimentos_pct']}% do total; "
            f"variação 30d: {usd['variacao_pct']}%"
        )
    finally:
        runtime.manager.shutdown()


if __name__ == "__main__":
    main()
