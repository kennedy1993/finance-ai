"""Descoberta das ferramentas MCP reais (evidência da Etapa 3).

Conecta a cada servidor, chama `tools/list` e imprime nome, descrição resumida e
parâmetros de cada ferramenta. Não executa nenhuma ferramenta e não imprime credenciais.

Uso:  uv run python scripts/discover_mcp.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp import Client  # noqa: E402
from mcp.client.stdio import StdioServerParameters  # noqa: E402

from config.settings import get_settings  # noqa: E402


def describe(tools) -> None:
    for tool in tools:
        first_line = (tool.description or "").strip().splitlines()[0][:90]
        props = (tool.input_schema or {}).get("properties", {})
        required = set((tool.input_schema or {}).get("required", []))
        params = ", ".join(f"{p}{'*' if p in required else ''}" for p in props) or "-"
        print(f"  • {tool.name}  ({params})\n      {first_line}")


async def discover(label: str, server, mode: str = "auto") -> None:
    print(f"\n=== {label} ===")
    try:
        async with Client(server, mode=mode, read_timeout_seconds=30) as client:
            result = await client.list_tools()
            print(f"  {len(result.tools)} ferramenta(s):")
            describe(result.tools)
    except Exception as exc:  # evidência: mostra o tipo do erro sem detalhes sensíveis
        print(f"  FALHA: {type(exc).__name__}: {str(exc)[:300]}")


async def main() -> None:
    s = get_settings()
    plaid_params = StdioServerParameters(
        command="uvx",
        args=["--quiet", "--with", "mcp>=1.9,<2", "mcp-server-plaid==0.1.0"],
        env={
            "PLAID_CLIENT_ID": s.plaid_client_id.get_secret_value() if s.plaid_client_id else "",
            "PLAID_SECRET": s.plaid_secret.get_secret_value() if s.plaid_secret else "",
        },
    )
    # "legacy": o servidor oficial usa o SDK 1.x (handshake `initialize` clássico).
    await discover("Plaid MCP (oficial, STDIO)", plaid_params, mode="legacy")
    await discover("Pluggy MCP (Streamable HTTP)", s.pluggy_mcp_url)


if __name__ == "__main__":
    asyncio.run(main())
