"""Servidor MCP `finance-data`: leitura de dados bancários da Plaid Sandbox.

Por que este servidor existe
----------------------------
O servidor oficial `mcp-server-plaid` só cria Itens Sandbox e pesquisa documentação;
ele NÃO consulta contas, saldos ou transações. Este servidor preenche essa lacuna
expondo, via MCP, apenas operações de LEITURA da API Plaid.

Como é executado
----------------
Como subprocesso STDIO iniciado pelo `mcp_layer.client_manager`:
    python -m mcp_servers.finance_data_server
Recebe pelo ambiente (nunca por argumentos de ferramenta):
    PLAID_CLIENT_ID, PLAID_SECRET  -> credenciais Sandbox
    PLAID_ACCESS_TOKEN             -> token do Item criado pelo servidor oficial

Regras
------
- STDOUT é o canal do protocolo MCP: nada pode ser impresso nele. Logs vão para STDERR.
- Nenhuma ferramenta movimenta dinheiro; todas são anotadas com read_only_hint=True.
- Erros da Plaid são reduzidos a `error_code` + `error_message` (sem cabeçalhos/credenciais).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from typing import Any

import plaid
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from plaid.api import plaid_api
from plaid.model.accounts_balance_get_request import AccountsBalanceGetRequest
from plaid.model.accounts_get_request import AccountsGetRequest
from plaid.model.country_code import CountryCode
from plaid.model.institutions_get_by_id_request import InstitutionsGetByIdRequest
from plaid.model.item_get_request import ItemGetRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest
from plaid.model.transactions_sync_request_options import TransactionsSyncRequestOptions

logging.basicConfig(
    stream=sys.stderr, level=logging.INFO, format="%(levelname)s finance-data: %(message)s"
)
log = logging.getLogger("finance-data")

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)
SYNC_PAGE_SIZE = 500
SYNC_READY_RETRIES = 20  # até ~40 s de espera, só na primeira consulta do Item
SYNC_RETRY_DELAY_S = 2.0
HISTORICAL_COMPLETE = "HISTORICAL_UPDATE_COMPLETE"
SYNC_SETTLE_PASSES = 3  # passadas extras após "completo", até não haver novidades
SYNC_SETTLE_DELAY_S = 1.5

server = MCPServer(
    "finance-data",
    instructions="Leitura (somente) de contas, saldos e transações da Plaid Sandbox.",
    version="0.1.0",
)


# --------------------------------------------------------------------------- #
# Infraestrutura
# --------------------------------------------------------------------------- #
def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    return value


def _build_client() -> plaid_api.PlaidApi:
    configuration = plaid.Configuration(
        host=plaid.Environment.Sandbox,  # fixo: este projeto nunca acessa produção
        api_key={
            "clientId": _required_env("PLAID_CLIENT_ID"),
            "secret": _required_env("PLAID_SECRET"),
        },
    )
    return plaid_api.PlaidApi(plaid.ApiClient(configuration))


_client: plaid_api.PlaidApi | None = None


def _plaid() -> plaid_api.PlaidApi:
    global _client
    if _client is None:
        _client = _build_client()
    return _client


def _token() -> str:
    return _required_env("PLAID_ACCESS_TOKEN")


def _jsonable(obj: Any) -> Any:
    """Converte modelos da plaid-python (datas, enums) em JSON puro."""
    if hasattr(obj, "to_dict"):
        obj = obj.to_dict()
    return json.loads(json.dumps(obj, default=str))


def _plaid_error(exc: plaid.ApiException) -> ToolError:
    """Erro seguro: só o código e a mensagem pública da Plaid."""
    try:
        body = json.loads(exc.body or "{}")
        code = body.get("error_code", "UNKNOWN")
        message = body.get("error_message", "Erro na API Plaid.")
    except (TypeError, ValueError):
        code, message = "UNKNOWN", "Erro na API Plaid."
    log.warning("Plaid API error: %s", code)
    return ToolError(f"Plaid {code}: {message}")


# --------------------------------------------------------------------------- #
# Estado de transações (sincronização incremental via cursor)
# --------------------------------------------------------------------------- #
_tx_by_id: dict[str, dict[str, Any]] = {}
_tx_cursor: str = ""
_tx_status: str = "UNKNOWN"


_tx_settled = False  # True depois que o histórico completo foi carregado e estabilizou


def _sync_transactions() -> None:
    """Sincroniza; na primeira vez, espera o histórico completo e estável."""
    global _tx_settled
    if _tx_settled:
        _sync_pass()  # incremental: só novidades desde o último cursor
        return
    _wait_for_history()
    if _tx_status == HISTORICAL_COMPLETE:
        # O status pode virar "completo" um instante antes de o histórico aparecer no
        # sync. Repetimos até uma rodada não trazer nada novo.
        for _ in range(SYNC_SETTLE_PASSES):
            time.sleep(SYNC_SETTLE_DELAY_S)
            if _sync_pass() == 0:
                break
        _tx_settled = True


def _sync_pass() -> int:
    """Uma passada completa de /transactions/sync (todas as páginas). Retorna nº de mudanças."""
    global _tx_cursor, _tx_status
    changes = 0
    has_more = True
    while has_more:
        request = TransactionsSyncRequest(
            access_token=_token(),
            cursor=_tx_cursor,
            count=SYNC_PAGE_SIZE,
            options=TransactionsSyncRequestOptions(include_personal_finance_category=True),
        )
        resp = _jsonable(_plaid().transactions_sync(request))
        for tx in resp.get("added", []) + resp.get("modified", []):
            _tx_by_id[tx["transaction_id"]] = tx
            changes += 1
        for removed in resp.get("removed", []):
            _tx_by_id.pop(removed.get("transaction_id"), None)
            changes += 1
        _tx_cursor = resp.get("next_cursor", _tx_cursor)
        _tx_status = resp.get("transactions_update_status", "UNKNOWN")
        has_more = bool(resp.get("has_more"))
    return changes


def _wait_for_history() -> None:
    for attempt in range(SYNC_READY_RETRIES):
        _sync_pass()
        # Logo após criar o Item, a Plaid entrega primeiro uma carga parcial
        # (INITIAL_UPDATE_COMPLETE) e só depois o histórico completo e categorizado
        # (HISTORICAL_UPDATE_COMPLETE). Parar antes disso gera respostas que mudam
        # conforme o momento da consulta — por isso esperamos o histórico.
        if _tx_status == HISTORICAL_COMPLETE:
            return
        log.info("Histórico ainda não completo (%s; tentativa %d).", _tx_status, attempt + 1)
        time.sleep(SYNC_RETRY_DELAY_S)
    log.warning("Histórico não ficou completo a tempo; dados parciais (%s).", _tx_status)


def _slim_transaction(tx: dict[str, Any]) -> dict[str, Any]:
    pfc = tx.get("personal_finance_category") or {}
    return {
        "transaction_id": tx.get("transaction_id"),
        "account_id": tx.get("account_id"),
        "date": tx.get("date"),
        "authorized_date": tx.get("authorized_date"),
        "name": tx.get("name"),
        "merchant_name": tx.get("merchant_name"),
        "amount": tx.get("amount"),
        "iso_currency_code": tx.get("iso_currency_code"),
        "unofficial_currency_code": tx.get("unofficial_currency_code"),
        "category_primary": pfc.get("primary"),
        "category_detailed": pfc.get("detailed"),
        "payment_channel": tx.get("payment_channel"),
        "pending": tx.get("pending"),
    }


# --------------------------------------------------------------------------- #
# Ferramentas MCP (somente leitura)
# --------------------------------------------------------------------------- #
@server.tool(annotations=READ_ONLY)
def get_item_info() -> dict[str, Any]:
    """Instituição financeira e produtos do Item Plaid conectado."""
    try:
        item = _jsonable(_plaid().item_get(ItemGetRequest(access_token=_token())))["item"]
        institution: dict[str, Any] = {"institution_id": item.get("institution_id"), "name": None}
        if item.get("institution_id"):
            inst = _plaid().institutions_get_by_id(
                InstitutionsGetByIdRequest(
                    institution_id=item["institution_id"], country_codes=[CountryCode("US")]
                )
            )
            institution["name"] = _jsonable(inst)["institution"].get("name")
        return {
            "item_id": item.get("item_id"),
            "institution": institution,
            "products": item.get("products", []),
            "source": "Plaid Sandbox /item/get + /institutions/get_by_id",
        }
    except plaid.ApiException as exc:
        raise _plaid_error(exc) from None


@server.tool(annotations=READ_ONLY)
def get_accounts() -> dict[str, Any]:
    """Contas do Item com tipo, subtipo, moeda e saldos em cache (/accounts/get)."""
    try:
        resp = _jsonable(_plaid().accounts_get(AccountsGetRequest(access_token=_token())))
        return {"accounts": resp.get("accounts", []), "source": "Plaid Sandbox /accounts/get"}
    except plaid.ApiException as exc:
        raise _plaid_error(exc) from None


@server.tool(annotations=READ_ONLY)
def get_balances() -> dict[str, Any]:
    """Saldos atualizados em tempo real de todas as contas (/accounts/balance/get)."""
    try:
        resp = _jsonable(
            _plaid().accounts_balance_get(AccountsBalanceGetRequest(access_token=_token()))
        )
        return {
            "accounts": resp.get("accounts", []),
            "source": "Plaid Sandbox /accounts/balance/get",
        }
    except plaid.ApiException as exc:
        raise _plaid_error(exc) from None


@server.tool(annotations=READ_ONLY)
def get_transactions() -> dict[str, Any]:
    """Todas as transações disponíveis do Item (/transactions/sync, incremental).

    Convenção Plaid: amount > 0 = saída de dinheiro; amount < 0 = entrada.
    """
    try:
        _sync_transactions()
    except plaid.ApiException as exc:
        raise _plaid_error(exc) from None
    transactions = sorted(
        (_slim_transaction(tx) for tx in _tx_by_id.values()),
        key=lambda t: (t["date"] or "", t["transaction_id"] or ""),
        reverse=True,
    )
    return {
        "transactions": transactions,
        "count": len(transactions),
        "update_status": _tx_status,
        "complete": _tx_status == HISTORICAL_COMPLETE,
        "sign_convention": "amount > 0 = saída (despesa); amount < 0 = entrada (receita)",
        "source": "Plaid Sandbox /transactions/sync",
    }


if __name__ == "__main__":
    server.run("stdio")
