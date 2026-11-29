"""Evidências da Etapa 3: conexões, Item Sandbox, contas, saldos e transações via MCP.

Não imprime credenciais nem o access_token.
Uso:  uv run python scripts/stage3_evidence.py
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import get_settings  # noqa: E402
from mcp_layer.bootstrap import start_mcp  # noqa: E402


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def main() -> None:
    runtime = start_mcp(get_settings())
    mgr = runtime.manager
    try:
        section("1. Status das conexões MCP")
        for st in mgr.status().values():
            print(f"- {st.spec.label} [{st.spec.transport}]: {st.state.value}")
            if st.error:
                print(f"    erro: {st.error}")
            print(f"    liberadas ({len(st.tools)}): {', '.join(t.name for t in st.tools)}")
            if st.ignored_tools:
                print(f"    bloqueadas pela allowlist: {len(st.ignored_tools)}")
        for err in runtime.errors:
            print(f"! {err}")
        if not runtime.finance_data_ready:
            return

        section("2. Item Sandbox criado via MCP oficial (get_sandbox_access_token)")
        print(runtime.item)
        info = mgr.call_tool("finance-data", "get_item_info").structured
        print(
            f"Instituição: {info['institution']['name']} ({info['institution']['institution_id']})"
        )
        print(f"Produtos: {info['products']}")

        section("3. Contas e saldos (get_balances)")
        bal = mgr.call_tool("finance-data", "get_balances").structured
        header = ("conta", 28, "<"), ("tipo/subtipo", 24, "<"), ("moeda", 5, "<")
        header += ("available", 12, ">"), ("current", 12, ">"), ("limit", 10, ">")
        print(" ".join(f"{name:{align}{width}}" for name, width, align in header))
        for a in bal["accounts"]:
            b = a["balances"]
            print(
                f"{a['name'][:28]:28} {a['type'] + '/' + str(a.get('subtype')):24} "
                f"{str(b.get('iso_currency_code')):5} {str(b.get('available')):>12} "
                f"{str(b.get('current')):>12} {str(b.get('limit')):>10}"
            )

        section("4. Transações (get_transactions)")
        tx = mgr.call_tool("finance-data", "get_transactions").structured
        items = tx["transactions"]
        print(f"Total: {tx['count']} | status: {tx['update_status']}")
        if items:
            dates = sorted(t["date"] for t in items)
            print(f"Período: {dates[0]} a {dates[-1]}")
            out = sum(t["amount"] for t in items if t["amount"] > 0)
            inc = -sum(t["amount"] for t in items if t["amount"] < 0)
            print(f"Saídas (amount>0): {out:,.2f} | Entradas (amount<0): {inc:,.2f}")
            print("Categorias:", Counter(t["category_primary"] for t in items).most_common(5))
            print("\nÚltimas 5:")
            for t in items[:5]:
                print(
                    f"  {t['date']}  {t['amount']:>9.2f} {t['iso_currency_code']}  {t['name'][:40]}"
                )

        section("5. Pluggy MCP — busca na documentação")
        status = mgr.status().get("pluggy")
        if status and status.state.value == "conectado":
            text = mgr.call_tool(
                "pluggy", "search_docs", {"query": "o que é um item no Open Finance", "limit": 2}
            ).text
            print(text[:700])
    finally:
        mgr.shutdown()


if __name__ == "__main__":
    main()
