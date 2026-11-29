"""Testes do agente, das ferramentas e do provedor (sem rede: LLM e MCP falsos)."""

import json
from datetime import date
from types import SimpleNamespace

import httpx2
import openai
import pytest

from core.ai_agent import FinancialAgent
from core.conversation import Conversation
from core.llm.base import LLMError, LLMResponse, ToolCall
from core.llm.openai_compatible import OpenAICompatibleProvider
from core.tools import FinanceToolbox, ToolExecutionError
from services.account_service import AccountService
from services.transaction_service import TransactionService


# --------------------------------------------------------------- fakes
class ScriptedProvider:
    """LLM falso: devolve respostas pré-definidas e registra o que recebeu."""

    name = "fake"

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, messages, tools):
        self.calls.append({"messages": list(messages), "tools": list(tools)})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def call(name, args=None, cid="c1"):
    return LLMResponse(
        content="", tool_calls=(ToolCall(cid, name, json.dumps(args or {})),), model="fake"
    )


def text(content):
    return LLMResponse(content=content, model="fake")


@pytest.fixture
def toolbox(source):
    return FinanceToolbox(
        AccountService(source), TransactionService(source), docs_search=lambda q: f"doc:{q}"
    )


def make_agent(provider, toolbox, **kw):
    return FinancialAgent(provider, toolbox, clock=lambda: date(2026, 11, 28), **kw)


# --------------------------------------------------------------- agente
def test_tool_loop_returns_answer_with_trace_and_conversation(toolbox):
    provider = ScriptedProvider(call("obter_resumo_saldos"), text("Seu saldo é US$ 1.320,00."))
    conv = Conversation()
    answer = make_agent(provider, toolbox).respond(conv, "Qual é o meu saldo total?")

    assert answer.text == "Seu saldo é US$ 1.320,00."
    assert [t.name for t in answer.trace] == ["obter_resumo_saldos"]
    assert answer.trace[0].ok
    tool_msg = provider.calls[1]["messages"][-1]
    assert tool_msg.role == "tool" and tool_msg.tool_call_id == "c1"
    payload = json.loads(tool_msg.content)
    assert payload["saldo_atual_em_contas_fmt"] == "US$ 1.320,00"
    assert payload["divida_cartoes_fmt"] == "US$ 410,00"
    assert conv.turns[0].question == "Qual é o meu saldo total?"


def test_system_prompt_has_date_and_rules(toolbox):
    provider = ScriptedProvider(text("ok"))
    make_agent(provider, toolbox).respond(Conversation(), "oi")
    system = provider.calls[0]["messages"][0]
    assert system.role == "system"
    assert "28/11/2026" in system.content and "novembro de 2026" in system.content
    assert "Nunca invente" in system.content
    assert "DÍVIDA" in system.content


def test_invalid_arguments_are_reported_to_model_not_executed(toolbox):
    provider = ScriptedProvider(call("maiores_despesas", {"n": 0}), text("Não consegui."))
    answer = make_agent(provider, toolbox).respond(Conversation(), "maiores despesas")
    assert answer.trace[0].ok is False
    assert "Argumentos inválidos" in answer.trace[0].error
    assert "erro" in json.loads(provider.calls[1]["messages"][-1].content)


def test_unknown_tool_and_bad_json(toolbox):
    bad_json = LLMResponse(content="", tool_calls=(ToolCall("c2", "obter_contas", "{oops"),))
    provider = ScriptedProvider(call("transferir_dinheiro"), bad_json, text("fim"))
    answer = make_agent(provider, toolbox).respond(Conversation(), "x")
    assert [t.ok for t in answer.trace] == [False, False]
    assert "não existe" in answer.trace[0].error
    assert "JSON" in answer.trace[1].error


def test_data_unavailable_is_reported(source):
    class Down:
        def fetch(self, tool):
            from services.data_source import DataUnavailableError

            raise DataUnavailableError("Servidor MCP 'finance-data' indisponível.")

    tb = FinanceToolbox(AccountService(Down()), TransactionService(Down()))
    provider = ScriptedProvider(call("obter_resumo_saldos"), text("Indisponível."))
    answer = make_agent(provider, tb).respond(Conversation(), "saldo?")
    assert "indisponível" in answer.trace[0].error


def test_llm_failure_does_not_fabricate_and_is_not_saved(toolbox):
    provider = ScriptedProvider(LLMError("Limite de uso do provedor atingido.", retryable=True))
    conv = Conversation()
    answer = make_agent(provider, toolbox).respond(conv, "saldo?")
    assert answer.failed
    assert "Limite de uso" in answer.text
    assert conv.turns == []


def test_last_round_forces_text_answer(toolbox):
    provider = ScriptedProvider(
        call("obter_contas", cid="a"), call("obter_contas", cid="b"), text("resposta final")
    )
    answer = make_agent(provider, toolbox, max_tool_rounds=2).respond(Conversation(), "contas")
    assert answer.text == "resposta final"
    assert provider.calls[-1]["tools"] == []  # última rodada sem ferramentas


def test_history_is_sent_on_next_question(toolbox):
    conv = Conversation()
    make_agent(ScriptedProvider(text("R1")), toolbox).respond(conv, "P1")
    provider = ScriptedProvider(text("R2"))
    make_agent(provider, toolbox).respond(conv, "P2")
    roles = [(m.role, m.content) for m in provider.calls[0]["messages"][1:]]
    assert roles == [("user", "P1"), ("assistant", "R1"), ("user", "P2")]


# ------------------------------------------------------------ ferramentas
def test_specs_are_clean_json_schema(toolbox):
    specs = {s.name: s for s in toolbox.specs()}
    assert "buscar_documentacao_open_finance" in specs
    assert len(specs) == 11
    params = specs["listar_transacoes"].parameters
    assert params["additionalProperties"] is False
    assert all("anyOf" not in p and "title" not in p for p in params["properties"].values())
    # Opcionais aceitam null (a Groq recusa a chamada inteira se o modelo mandar null).
    assert params["properties"]["start"]["type"] == ["string", "null"]
    assert params["properties"]["limit"]["type"] == "integer"  # não opcional-nulo
    assert specs["maiores_despesas"].parameters["required"] == ["n"]


def test_null_optional_arguments_are_accepted(toolbox):
    out = toolbox.execute("padroes_de_consumo", {"start": None, "end": None})
    assert out.payload["disponivel"] is True


def test_list_transactions_filters_category(toolbox):
    out = toolbox.execute(
        "listar_transacoes",
        {"category": "FOOD_AND_DRINK", "kind": "despesa", "start": "2026-11-01"},
    )
    assert out.payload["total_encontrado"] == 2
    assert {t["categoria"] for t in out.payload["transacoes"]} == {"Alimentação"}
    assert out.payload["periodo_consultado"]["inicio"] == "01/11/2026"


def test_account_tool_explains_credit_card_semantics(toolbox):
    out = toolbox.execute("obter_contas", {})
    card = next(c for c in out.payload["contas"] if c["grupo"] == "Cartão de crédito")
    assert "DÍVIDA" in card["significado"]
    assert card["saldo_atual_fmt"] == "US$ 410,00"
    assert out.artifacts and out.artifacts[0].title == "Contas conectadas"


def test_period_summary_flags_missing_income(source):
    tb = FinanceToolbox(AccountService(source), TransactionService(source))
    out = tb.execute("resumo_do_periodo", {"start": "2026-10-01", "end": "2026-10-31"})
    assert out.payload["observacao"] and "receita" in out.payload["observacao"]


def test_category_chart_artifact(toolbox):
    out = toolbox.execute("gastos_por_categoria", {"start": "2026-11-01", "end": "2026-11-30"})
    assert out.artifacts[0].chart == {"type": "bar", "x": "categoria", "y": "total"}
    assert out.payload["categorias"][0]["categoria"] == "Viagens"


def test_category_breakdown_by_subcategory(source):
    from tests.conftest import TRANSACTIONS, FakeSource

    txs = [dict(t) for t in TRANSACTIONS]
    for t in txs:
        if t["category_primary"] == "FOOD_AND_DRINK":
            t["category_detailed"] = "FOOD_AND_DRINK_COFFEE"
    src = FakeSource(transactions=txs)
    tb = FinanceToolbox(AccountService(src), TransactionService(src))
    out = tb.execute("gastos_por_categoria", {"categoria": "FOOD_AND_DRINK"})
    assert out.payload["categoria"] == "Alimentação"
    assert out.payload["subcategorias"][0]["subcategoria"] == "Cafeterias"
    assert out.payload["subcategorias"][0]["total_fmt"] == "US$ 24,00"  # 5 + 7 + 12


def test_top_expenses_reports_ties(toolbox):
    out = toolbox.execute("maiores_despesas", {"n": 1})
    assert out.payload["despesas"][0]["descricao"] == "United Airlines"
    assert out.payload["empatadas_com_a_ultima_fora_da_lista"]["quantidade"] == 0


def test_top_n_requires_explicit_quantity(toolbox):
    with pytest.raises(ToolExecutionError, match="n"):
        toolbox.execute("maiores_despesas", {})


def test_citation_marks_are_removed(toolbox):
    provider = ScriptedProvider(text("Saldo: US$ 1,00 【obter_contas†0】."))
    answer = make_agent(provider, toolbox).respond(Conversation(), "saldo")
    assert answer.text == "Saldo: US$ 1,00 ."


def test_partial_data_warning(source):
    from tests.conftest import FakeSource

    src = FakeSource()
    src.data["get_transactions"] = {**src.data["get_transactions"], "complete": False}
    tb = FinanceToolbox(AccountService(src), TransactionService(src))
    out = tb.execute("resumo_do_periodo", {})
    assert "aviso_dados_parciais" in out.payload


def test_patterns_payload_has_explicit_windows(toolbox):
    out = toolbox.execute("padroes_de_consumo", {})
    usd = out.payload["por_moeda"]["USD"]
    assert usd["janela_recente"]["inicio"] == "19/10/2026"
    assert usd["janela_recente"]["fim"] == "17/11/2026"
    assert usd["janela_recente"]["total_fmt"] == "US$ 532,00"


def test_patterns_ties_have_translated_name_and_value():
    from tests.conftest import FakeSource, tx

    txs = [
        tx("a", "chk", "2026-11-02", "A", 100.0, "TRAVEL", "A"),
        tx("b", "chk", "2026-11-03", "B", 90.0, "FOOD_AND_DRINK", "B"),
        tx("c", "chk", "2026-11-04", "C", 50.0, "RENT_AND_UTILITIES", "C"),
        tx("d", "chk", "2026-11-05", "D", 50.0, "TRANSPORTATION", "D"),
    ]
    src = FakeSource(transactions=txs)
    out = FinanceToolbox(AccountService(src), TransactionService(src)).execute(
        "padroes_de_consumo", {}
    )
    usd = out.payload["por_moeda"]["USD"]
    assert usd["categorias_empatadas_com_a_3a_fora_do_top3"] == [
        {"nome": "Transporte", "total_fmt": "US$ 50,00"}
    ]
    assert usd["estabelecimentos_empatados_com_o_3o_fora_do_top3"] == [
        {"nome": "D", "total_fmt": "US$ 50,00"}
    ]


def test_extra_arguments_rejected(toolbox):
    with pytest.raises(ToolExecutionError):
        toolbox.execute("obter_contas", {"access_token": "x"})


# --------------------------------------------------------------- provedor
def _status_error(cls, status):
    request = httpx2.Request("POST", "https://example.test/v1/chat/completions")
    return cls("erro", response=httpx2.Response(status, request=request), body=None)


def _completion(model, content="olá"):
    message = SimpleNamespace(content=content, tool_calls=None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        model=model,
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
    )


class FakeClient:
    def __init__(self, behavior):
        self.models_called = []
        self.behavior = behavior
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.models_called.append(kwargs["model"])
        result = self.behavior(kwargs["model"])
        if isinstance(result, Exception):
            raise result
        return result


def provider_with(behavior):
    client = FakeClient(behavior)
    p = OpenAICompatibleProvider(
        api_key="k", base_url="https://x", model="big", fallback_model="small", client=client
    )
    return p, client


def test_rate_limit_falls_back_to_secondary_model():
    p, client = provider_with(
        lambda m: _status_error(openai.RateLimitError, 429) if m == "big" else _completion(m)
    )
    response = p.complete([], [])
    assert client.models_called == ["big", "small"]
    assert response.model == "small"


def test_authentication_error_is_final_and_safe():
    p, client = provider_with(lambda m: _status_error(openai.AuthenticationError, 401))
    with pytest.raises(LLMError) as exc:
        p.complete([], [])
    assert client.models_called == ["big"]  # não tenta a reserva com chave inválida
    assert "LLM_API_KEY" in str(exc.value) and "k" != str(exc.value)


def test_tool_calls_are_translated():
    def behavior(model):
        fn = SimpleNamespace(name="obter_contas", arguments="{}")
        msg = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="t1", function=fn)])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], model=model, usage=None)

    p, _ = provider_with(behavior)
    response = p.complete([], [])
    assert response.tool_calls == (ToolCall("t1", "obter_contas", "{}"),)
    assert response.content == ""
