"""Ferramentas de domínio disponíveis ao agente (a "caixa de ferramentas").

Fluxo de uma chamada:
    modelo -> ToolCall(nome, JSON) -> FinanceToolbox.execute()
        -> valida argumentos (Pydantic, utils.validators)
        -> serviços (services/*) -> MCP finance-data / Pluggy
        -> ToolOutput(payload p/ o modelo, artifacts p/ a interface)

Princípios:
- Só estas ferramentas existem para o modelo (allowlist por construção). Nenhuma
  movimenta dinheiro.
- Números são calculados pelos serviços/Pandas; o payload traz valores numéricos E
  formatados (pt-BR, com moeda), além do significado e da fonte dos dados.
- Dados de contas/transações são carregados uma vez por pergunta (cache por turno).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from pydantic import BaseModel, ValidationError

from core.llm.base import ToolSpec
from models.financial import Account, AccountGroup
from services import analytics_service as an
from services.account_service import PLAID_SOURCE, AccountService, summarize_balances
from services.transaction_service import TransactionService, filter_frame
from utils.formatters import (
    GROUP_LABELS,
    KIND_LABELS,
    category_label,
    format_date,
    format_money,
    format_money_map,
    subcategory_label,
)
from utils.validators import (
    CategoryBreakdown,
    DocsQuery,
    NoArguments,
    PeriodFilter,
    TimeSeriesQuery,
    TopN,
    TransactionQuery,
)

MAX_PAYLOAD_CHARS = 12_000
BALANCE_MEANING = {
    AccountGroup.CASH: "saldo_atual = dinheiro na conta; saldo_disponivel = quanto pode ser "
    "usado agora (pode ser menor por transações pendentes).",
    AccountGroup.CREDIT: "saldo_atual = DÍVIDA do cartão (valor devido, NÃO é dinheiro "
    "disponível); saldo_disponivel = limite de crédito livre; limite = limite total.",
    AccountGroup.LOAN: "saldo_atual = saldo devedor do empréstimo (dívida).",
    AccountGroup.INVESTMENT: "saldo_atual = valor da carteira de investimentos.",
    AccountGroup.OTHER: "Natureza do saldo não classificada.",
}


class ToolExecutionError(RuntimeError):
    """Erro seguro devolvido ao modelo (ele deve informar o usuário, não inventar)."""


@dataclass
class Artifact:
    """Tabela/gráfico gerado por uma ferramenta, para a interface exibir."""

    title: str
    data: pd.DataFrame
    chart: dict[str, str] | None = None  # {"type": "bar|line|pie", "x": col, "y": col}


@dataclass
class ToolOutput:
    payload: dict[str, Any]
    artifacts: list[Artifact] = field(default_factory=list)

    def to_model_text(self) -> str:
        text = json.dumps(self.payload, ensure_ascii=False, default=str)
        if len(text) > MAX_PAYLOAD_CHARS:
            text = text[:MAX_PAYLOAD_CHARS] + '… [resultado truncado; refine o período/filtro]"'
        return text


@dataclass(frozen=True)
class _Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[Any], ToolOutput]


def _llm_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema enxuto para o modelo: remove títulos; `X | None` vira tipo anulável.

    Importante: opcionais precisam aceitar `null`. Modelos às vezes enviam
    `"start": null`, e provedores como a Groq validam a chamada contra o schema no
    servidor — sem o `null`, a requisição inteira é recusada (`tool_use_failed`).
    """
    schema = model.model_json_schema()
    props: dict[str, Any] = {}
    for name, prop in schema.get("properties", {}).items():
        prop = dict(prop)
        if "anyOf" in prop:
            options = prop.pop("anyOf")
            non_null = [p for p in options if p.get("type") != "null"]
            if non_null:
                prop.update(non_null[0])
                if len(non_null) < len(options) and isinstance(prop.get("type"), str):
                    prop["type"] = [prop["type"], "null"]
        prop.pop("title", None)
        if prop.get("default") is None:
            prop.pop("default", None)
        props[name] = prop
    return {
        "type": "object",
        "properties": props,
        "required": schema.get("required", []),
        "additionalProperties": False,
    }


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err["loc"]) or "argumentos"
        parts.append(f"{loc}: {err['msg']}")
    return "Argumentos inválidos — " + "; ".join(parts)


class FinanceToolbox:
    def __init__(
        self,
        accounts: AccountService,
        transactions: TransactionService,
        docs_search: Callable[[str], str] | None = None,
    ) -> None:
        self._accounts_service = accounts
        self._transactions_service = transactions
        self._docs_search = docs_search
        self._accounts: list[Account] | None = None
        self._frame: pd.DataFrame | None = None
        self._tools = self._build_tools()

    # ------------------------------------------------------------- registro
    def _build_tools(self) -> dict[str, _Tool]:
        tools = [
            _Tool(
                "obter_contas",
                "Lista a instituição e todas as contas conectadas (tipo, moeda, saldo atual, "
                "saldo disponível, limite) com o significado de cada saldo.",
                NoArguments,
                self._obter_contas,
            ),
            _Tool(
                "obter_resumo_saldos",
                "Saldo total em contas bancárias, dívida de cartões, limite livre, saldo devedor "
                "de empréstimos e investimentos — cada um separado, por moeda.",
                NoArguments,
                self._obter_resumo_saldos,
            ),
            _Tool(
                "resumo_do_periodo",
                "Totais do período por tipo: despesas (consumo), receitas, pagamentos de "
                "dívida, transferências e estornos.",
                PeriodFilter,
                self._resumo_do_periodo,
            ),
            _Tool(
                "listar_transacoes",
                "Lista transações (mais recentes primeiro), com filtros opcionais de período, "
                "categoria Plaid (ex.: FOOD_AND_DRINK) e tipo.",
                TransactionQuery,
                self._listar_transacoes,
            ),
            _Tool(
                "gastos_por_categoria",
                "Gastos de consumo agrupados por categoria, com participação percentual. "
                "Informe `categoria` para detalhar uma categoria por subcategoria — use isso "
                "para perguntas específicas (ex.: restaurantes, cafés, táxi, passagens).",
                CategoryBreakdown,
                self._gastos_por_categoria,
            ),
            _Tool(
                "gastos_por_estabelecimento",
                "Estabelecimentos/comerciantes com maior concentração de gastos.",
                TopN,
                self._gastos_por_estabelecimento,
            ),
            _Tool(
                "maiores_despesas",
                "As N maiores despesas de consumo do período.",
                TopN,
                self._maiores_despesas,
            ),
            _Tool(
                "evolucao_dos_gastos",
                "Evolução dos gastos de consumo ao longo do tempo (dia, semana ou mês).",
                TimeSeriesQuery,
                self._evolucao_dos_gastos,
            ),
            _Tool(
                "gastos_por_conta",
                "Distribuição dos gastos de consumo por conta/cartão.",
                PeriodFilter,
                self._gastos_por_conta,
            ),
            _Tool(
                "padroes_de_consumo",
                "Resumo dos padrões: categorias e estabelecimentos dominantes, média semanal, "
                "semana de pico, dia da semana com mais gastos e tendência de 30 dias.",
                PeriodFilter,
                self._padroes_de_consumo,
            ),
        ]
        if self._docs_search is not None:
            tools.append(
                _Tool(
                    "buscar_documentacao_open_finance",
                    "Pesquisa a documentação da Pluggy sobre Open Finance brasileiro (conceitos, "
                    "APIs). NÃO contém dados do usuário.",
                    DocsQuery,
                    self._buscar_documentacao,
                )
            )
        return {t.name: t for t in tools}

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=t.name, description=t.description, parameters=_llm_schema(t.args_model))
            for t in self._tools.values()
        ]

    def reset_cache(self) -> None:
        self._accounts = None
        self._frame = None

    def execute(self, name: str, arguments: dict[str, Any]) -> ToolOutput:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolExecutionError(f"Ferramenta '{name}' não existe.")
        try:
            args = tool.args_model.model_validate(arguments)
        except ValidationError as exc:
            raise ToolExecutionError(_validation_message(exc)) from None
        return tool.handler(args)

    # ------------------------------------------------------------ dados base
    def _get_accounts(self) -> list[Account]:
        if self._accounts is None:
            self._accounts = self._accounts_service.get_accounts()
        return self._accounts

    def _get_frame(self) -> pd.DataFrame:
        if self._frame is None:
            self._frame = self._transactions_service.get_frame(self._get_accounts())
        return self._frame

    def _period(self, args: PeriodFilter) -> tuple[pd.DataFrame, dict[str, Any]]:
        df = self._get_frame()
        available = {
            "inicio": format_date(df["data"].min()) if not df.empty else None,
            "fim": format_date(df["data"].max()) if not df.empty else None,
        }
        filtered = filter_frame(df, start=args.start, end=args.end)
        meta = {
            "periodo_consultado": {
                "inicio": format_date(args.start) if args.start else available["inicio"],
                "fim": format_date(args.end) if args.end else available["fim"],
            },
            "periodo_disponivel_nos_dados": available,
            "fonte": "Plaid Sandbox /transactions/sync via MCP finance-data",
        }
        if not self._transactions_service.last_complete:
            meta["aviso_dados_parciais"] = (
                "A Plaid ainda não terminou de carregar o histórico deste Item; os números "
                "podem estar incompletos. Avise o usuário."
            )
        return filtered, meta

    # ------------------------------------------------------------- handlers
    def _obter_contas(self, _: NoArguments) -> ToolOutput:
        accounts = self._get_accounts()
        item = self._accounts_service.get_item_info()
        rows = [
            {
                "conta": a.name,
                "final": a.mask,
                "grupo": GROUP_LABELS[a.group.value],
                "tipo": a.type,
                "subtipo": a.subtype,
                "moeda": a.balances.currency,
                "saldo_atual": a.balances.current,
                "saldo_atual_fmt": format_money(a.balances.current, a.balances.currency),
                "saldo_disponivel": a.balances.available,
                "saldo_disponivel_fmt": format_money(a.balances.available, a.balances.currency),
                "limite_fmt": format_money(a.balances.limit, a.balances.currency),
                "significado": BALANCE_MEANING[a.group],
            }
            for a in accounts
        ]
        table = pd.DataFrame(rows)[
            [
                "conta",
                "final",
                "grupo",
                "subtipo",
                "moeda",
                "saldo_atual_fmt",
                "saldo_disponivel_fmt",
            ]
        ].rename(
            columns={"saldo_atual_fmt": "saldo atual", "saldo_disponivel_fmt": "saldo disponível"}
        )
        return ToolOutput(
            payload={
                "instituicao": item.institution_name,
                "quantidade_contas": len(accounts),
                "contas": rows,
                "fonte": "Plaid Sandbox /accounts/balance/get via MCP finance-data",
            },
            artifacts=[Artifact("Contas conectadas", table)],
        )

    def _obter_resumo_saldos(self, _: NoArguments) -> ToolOutput:
        s = summarize_balances(self._get_accounts())
        return ToolOutput(
            payload={
                "saldo_atual_em_contas": s.cash_current,
                "saldo_atual_em_contas_fmt": format_money_map(s.cash_current),
                "saldo_disponivel_em_contas": s.cash_available,
                "saldo_disponivel_em_contas_fmt": format_money_map(s.cash_available),
                "contas_sem_saldo_disponivel_informado": s.cash_accounts_without_available,
                "divida_cartoes": s.credit_debt,
                "divida_cartoes_fmt": format_money_map(s.credit_debt),
                "limite_livre_cartoes_fmt": format_money_map(s.credit_available),
                "saldo_devedor_emprestimos_fmt": format_money_map(s.loan_debt),
                "investimentos_fmt": format_money_map(s.investments),
                "contas_por_grupo": {GROUP_LABELS[k]: v for k, v in s.accounts_by_group.items()},
                "regras": "Saldo em contas soma apenas contas bancárias (depository). Dívidas de "
                "cartão/empréstimo e limite de crédito NÃO são dinheiro disponível e não entram "
                "nesse total. Moedas diferentes nunca são somadas.",
                "saldo_atual_x_disponivel": "saldo ATUAL (current) = saldo contábil da conta; "
                "saldo DISPONÍVEL (available) = quanto pode ser usado agora. São valores "
                "diferentes: ao responder, nomeie corretamente cada um (informe os dois).",
                "fonte": PLAID_SOURCE,
            }
        )

    def _resumo_do_periodo(self, args: PeriodFilter) -> ToolOutput:
        df, meta = self._period(args)
        table = an.totals_by_kind(df)
        rows = [
            {
                "tipo": KIND_LABELS[r.tipo],
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "quantidade": r.quantidade,
            }
            for r in table.itertuples()
        ]
        kinds = set(table["tipo"])
        return ToolOutput(
            payload={
                **meta,
                "totais": rows,
                "observacao": None
                if "receita" in kinds
                else "Não há transações classificadas como receita (categoria INCOME) no período.",
                "definicoes": "Despesa = consumo. Pagamento de dívida e transferências são "
                "saídas, mas não consumo. Convenção Plaid: valor positivo = saída.",
            },
            artifacts=[Artifact("Totais do período", pd.DataFrame(rows))] if rows else [],
        )

    def _listar_transacoes(self, args: TransactionQuery) -> ToolOutput:
        df, meta = self._period(args)
        df = filter_frame(
            df,
            kinds=[args.kind] if args.kind else None,
            categories=[args.category] if args.category else None,
        )
        shown = df.head(args.limit)
        rows = [
            {
                "data": format_date(r.data),
                "descricao": r.descricao,
                "estabelecimento": r.estabelecimento,
                "categoria": category_label(r.categoria),
                "tipo": KIND_LABELS[r.tipo],
                "valor_fmt": format_money(r.valor, r.moeda),
                "conta": r.conta,
            }
            for r in shown.itertuples()
        ]
        return ToolOutput(
            payload={
                **meta,
                "total_encontrado": len(df),
                "exibidas": len(rows),
                "transacoes": rows,
            },
            artifacts=[Artifact("Transações", pd.DataFrame(rows))] if rows else [],
        )

    def _gastos_por_categoria(self, args: CategoryBreakdown) -> ToolOutput:
        df, meta = self._period(args)
        if args.categoria:
            return self._detalhar_categoria(df, meta, args.categoria)
        cats = an.spending_by_category(df)
        rows = [
            {
                "categoria": category_label(r.categoria),
                "codigo": r.categoria,
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "transacoes": r.quantidade,
                "participacao_pct": r.participacao_pct,
            }
            for r in cats.itertuples()
        ]
        table = pd.DataFrame(rows)
        return ToolOutput(
            payload={**meta, "categorias": rows},
            artifacts=[
                Artifact(
                    "Gastos por categoria", table, {"type": "bar", "x": "categoria", "y": "total"}
                )
            ]
            if rows
            else [],
        )

    def _detalhar_categoria(
        self, df: pd.DataFrame, meta: dict[str, Any], category: str
    ) -> ToolOutput:
        sub = an.spending_by_subcategory(df, category)
        rows = [
            {
                "subcategoria": subcategory_label(r.subcategoria),
                "codigo": r.subcategoria,
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "transacoes": r.quantidade,
                "participacao_na_categoria_pct": r.participacao_pct,
            }
            for r in sub.itertuples()
        ]
        detail = filter_frame(df, kinds=["despesa"], categories=[category])
        merchants = [
            {
                "estabelecimento": m.estabelecimento,
                "subcategoria": subcategory_label(m.subcategoria),
            }
            for m in detail.drop_duplicates("estabelecimento").itertuples()
        ]
        return ToolOutput(
            payload={
                **meta,
                "categoria": category_label(category),
                "subcategorias": rows,
                "estabelecimentos_por_subcategoria": merchants,
                "observacao": "Responda usando apenas as subcategorias que correspondem à "
                "pergunta; se nenhuma corresponder exatamente, diga isso.",
            },
            artifacts=[
                Artifact(
                    f"{category_label(category)} por subcategoria",
                    pd.DataFrame(rows),
                    {"type": "bar", "x": "subcategoria", "y": "total"},
                )
            ]
            if rows
            else [],
        )

    def _gastos_por_estabelecimento(self, args: TopN) -> ToolOutput:
        df, meta = self._period(args)
        m = an.top_merchants(df, args.n)
        rows = [
            {
                "estabelecimento": r.estabelecimento,
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "transacoes": r.quantidade,
                "ticket_medio_fmt": format_money(r.ticket_medio, r.moeda),
                "participacao_pct": r.participacao_pct,
            }
            for r in m.itertuples()
        ]
        return ToolOutput(
            payload={
                **meta,
                "estabelecimentos": rows,
                "empatados_com_o_ultimo_fora_da_lista": an.tied_names_left_out(
                    an.top_merchants(df, n=10_000), "total", "estabelecimento", args.n
                ),
            },
            artifacts=[
                Artifact(
                    "Gastos por estabelecimento",
                    pd.DataFrame(rows),
                    {"type": "bar", "x": "estabelecimento", "y": "total"},
                )
            ]
            if rows
            else [],
        )

    def _maiores_despesas(self, args: TopN) -> ToolOutput:
        df, meta = self._period(args)
        top = an.top_expenses(df, args.n)
        rows = [
            {
                "data": format_date(r.data),
                "descricao": r.descricao,
                "categoria": category_label(r.categoria),
                "valor_fmt": format_money(r.valor, r.moeda),
                "valor": r.valor,
                "moeda": r.moeda,
                "conta": r.conta,
            }
            for r in top.itertuples()
        ]
        tied = an.expense_tied_left_out(df, args.n)
        return ToolOutput(
            payload={
                **meta,
                "quantidade_solicitada": args.n,
                "despesas": rows,
                "criterio_desempate": "mesmo valor -> mais recente primeiro",
                "empatadas_com_a_ultima_fora_da_lista": {
                    "quantidade": len(tied),
                    "exemplos": tied[:10],
                },
            },
            artifacts=[Artifact("Maiores despesas", pd.DataFrame(rows))] if rows else [],
        )

    def _evolucao_dos_gastos(self, args: TimeSeriesQuery) -> ToolOutput:
        df, meta = self._period(args)
        series = an.spending_over_time(df, args.freq)
        label = {"D": "dia", "W": "semana (início)", "M": "mês"}[args.freq]
        rows = [
            {
                "periodo": format_date(r.periodo) if args.freq != "M" else f"{r.periodo:%m/%Y}",
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "transacoes": r.quantidade,
            }
            for r in series.itertuples()
        ]
        return ToolOutput(
            payload={**meta, "agrupamento": label, "serie": rows},
            artifacts=[
                Artifact(
                    "Evolução dos gastos",
                    pd.DataFrame(rows),
                    {"type": "line", "x": "periodo", "y": "total"},
                )
            ]
            if rows
            else [],
        )

    def _gastos_por_conta(self, args: PeriodFilter) -> ToolOutput:
        df, meta = self._period(args)
        acc = an.spending_by_account(df)
        rows = [
            {
                "conta": r.conta,
                "total_fmt": format_money(r.total, r.moeda),
                "total": r.total,
                "moeda": r.moeda,
                "transacoes": r.quantidade,
                "participacao_pct": r.participacao_pct,
            }
            for r in acc.itertuples()
        ]
        return ToolOutput(
            payload={**meta, "contas": rows},
            artifacts=[
                Artifact(
                    "Gastos por conta",
                    pd.DataFrame(rows),
                    {"type": "pie", "x": "conta", "y": "total"},
                )
            ]
            if rows
            else [],
        )

    def _padroes_de_consumo(self, args: PeriodFilter) -> ToolOutput:
        df, meta = self._period(args)
        patterns = an.spending_patterns(df)
        if patterns.get("disponivel"):
            for currency, p in patterns["por_moeda"].items():
                p["total_gastos_fmt"] = format_money(p["total_gastos"], currency)
                p["media_semanal_fmt"] = format_money(p["media_semanal"], currency)
                for c in p["categorias_top3"]:
                    c["categoria"] = category_label(c["categoria"])
                    c["total_fmt"] = format_money(c["total"], currency)
                for m in p["estabelecimentos_top3"]:
                    m["total_fmt"] = format_money(m["total"], currency)
                # Empatados: nome traduzido + valor (o mesmo do 3º colocado), sem deduções.
                for key, top, name_of in (
                    (
                        "categorias_empatadas_com_a_3a_fora_do_top3",
                        "categorias_top3",
                        category_label,
                    ),
                    (
                        "estabelecimentos_empatados_com_o_3o_fora_do_top3",
                        "estabelecimentos_top3",
                        str,
                    ),
                ):
                    third = p[top][-1]["total_fmt"] if p[top] else None
                    p[key] = [{"nome": name_of(n), "total_fmt": third} for n in p[key]]
                for key in ("semana_pico", "janela_recente", "janela_anterior"):
                    p[key]["inicio"] = format_date(p[key]["inicio"])
                    p[key]["fim"] = format_date(p[key]["fim"])
                    p[key]["total_fmt"] = format_money(p[key]["total"], currency)
            patterns["periodo"] = {k: format_date(v) for k, v in patterns["periodo"].items()}
        return ToolOutput(payload={**meta, **patterns})

    def _buscar_documentacao(self, args: DocsQuery) -> ToolOutput:
        assert self._docs_search is not None
        text = self._docs_search(args.pergunta)
        return ToolOutput(
            payload={"resultado": text[:4000], "fonte": "Documentação Pluggy via MCP Pluggy"}
        )
