"""Testes do gerenciador MCP com um servidor em processo (sem rede, sem Plaid)."""

from typing import Any

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_layer.client_manager import MCPClientManager, MCPError, ServerSpec, ServerState
from mcp_layer.plaid_client import SandboxItem, parse_sandbox_item


def make_server() -> MCPServer:
    server = MCPServer("fake")

    @server.tool()
    def saldo() -> dict[str, Any]:
        return {"valor": 100.0, "moeda": "USD"}

    @server.tool()
    def saldo_texto():  # sem anotação de retorno: o SDK devolve JSON só como texto
        return {"valor": 1.0}

    @server.tool()
    def falha() -> str:
        raise ToolError("Plaid ITEM_LOGIN_REQUIRED: login necessário")

    @server.tool()
    def transferir(valor: float) -> str:  # ferramenta "perigosa": fora da allowlist
        return "transferido"

    return server


@pytest.fixture
def manager():
    mgr = MCPClientManager(connect_timeout_s=10, call_timeout_s=10)
    status = mgr.connect(
        ServerSpec(
            name="fake",
            label="Fake",
            transport="in-process",
            target=make_server(),
            allowed_tools=frozenset({"saldo", "saldo_texto", "falha"}),
        )
    )
    assert status.state == ServerState.CONNECTED, status.error
    yield mgr
    mgr.shutdown()


def test_discovery_applies_allowlist(manager):
    status = manager.status()["fake"]
    assert {t.name for t in status.tools} == {"saldo", "saldo_texto", "falha"}
    assert status.ignored_tools == ["transferir"]


def test_call_allowed_tool_returns_structured(manager):
    result = manager.call_tool("fake", "saldo")
    assert result.ok
    assert result.structured == {"valor": 100.0, "moeda": "USD"}


def test_json_text_is_parsed_when_no_structured_output(manager):
    assert manager.call_tool("fake", "saldo_texto").structured == {"valor": 1.0}


def test_blocked_tool_cannot_be_called(manager):
    with pytest.raises(MCPError, match="não autorizada"):
        manager.call_tool("fake", "transferir", {"valor": 10})


def test_tool_error_becomes_mcp_error(manager):
    with pytest.raises(MCPError, match="ITEM_LOGIN_REQUIRED"):
        manager.call_tool("fake", "falha")


def test_unknown_server_is_unavailable(manager):
    with pytest.raises(MCPError, match="indisponível"):
        manager.call_tool("nao-existe", "saldo")


def test_disconnect_marks_stopped(manager):
    manager.disconnect("fake")
    assert manager.status()["fake"].state == ServerState.STOPPED
    assert not manager.is_connected("fake")


def test_unreachable_server_is_reported_not_raised():
    mgr = MCPClientManager(connect_timeout_s=10, call_timeout_s=5)
    try:
        status = mgr.connect(
            ServerSpec(
                name="off",
                label="Off",
                transport="streamable-http",
                target="http://127.0.0.1:9/mcp",
                allowed_tools=frozenset(),
            )
        )
        assert status.state == ServerState.UNAVAILABLE
        assert status.error
    finally:
        mgr.shutdown()


def test_parse_sandbox_item_and_hide_token():
    item = parse_sandbox_item("Access Token: access-sandbox-abc\nItem ID: item123")
    assert item == SandboxItem(access_token="access-sandbox-abc", item_id="item123")
    assert "access-sandbox-abc" not in repr(item)


@pytest.mark.parametrize(
    "text", ["Error 400: {'error_code': 'INVALID_API_KEYS'}", "resposta inesperada"]
)
def test_parse_sandbox_item_errors(text):
    with pytest.raises(MCPError):
        parse_sandbox_item(text)


def test_plaid_uvx_pins_match_lock_and_dockerfile():
    """O servidor oficial via uvx usa a mesma plaid-python do uv.lock e do Dockerfile."""
    import re
    import tomllib

    from config.settings import PROJECT_ROOT
    from mcp_layer import plaid_client

    lock = tomllib.loads((PROJECT_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = next(p["version"] for p in lock["package"] if p["name"] == "plaid-python")
    assert plaid_client.PLAID_SDK_PIN == f"plaid-python=={locked}"

    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
    prewarm = re.search(r"^RUN uvx (.+) --help", dockerfile, re.MULTILINE)
    assert prewarm, "Dockerfile deve pré-instalar o servidor MCP oficial"
    assert prewarm.group(1).replace('"', "").split() == plaid_client.UVX_ARGS
