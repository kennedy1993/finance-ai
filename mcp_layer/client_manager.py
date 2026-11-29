"""Gerenciador genérico de conexões MCP.

Problema que resolve
--------------------
O Streamlit reexecuta o script inteiro a cada interação e é síncrono; o MCP Python SDK
é assíncrono (anyio) e suas sessões precisam ficar ABERTAS entre as interações
(um subprocesso STDIO por servidor, não um por clique).

Solução
-------
- Um único event loop asyncio roda numa thread de fundo (daemon) durante toda a vida
  do processo. O app guarda o gerenciador em `st.cache_resource`.
- Cada servidor tem uma tarefa "worker" de longa duração que ENTRA no
  `async with Client(...)`, publica o cliente e espera o sinal de parada. Entrar e
  sair do contexto na MESMA tarefa é uma exigência do anyio (cancel scopes).
- O código síncrono (serviços, Streamlit) chama `call_tool()`, que agenda a coroutine
  no loop com `run_coroutine_threadsafe` e espera o resultado com tempo limite.

Segurança
---------
- Allowlist: ferramentas descobertas fora de `allowed_tools` são descartadas e
  nunca podem ser chamadas.
- Mensagens de erro expostas são curtas e não incluem ambiente/credenciais.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Mapping
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters

log = logging.getLogger(__name__)


class ServerState(StrEnum):
    CONNECTING = "conectando"
    CONNECTED = "conectado"
    UNAVAILABLE = "indisponível"
    STOPPED = "encerrado"


@dataclass(frozen=True)
class ServerSpec:
    """Como conectar a um servidor MCP."""

    name: str
    label: str
    transport: str  # "stdio" | "streamable-http" (informativo, para a UI)
    # Parâmetros STDIO, URL HTTP ou (só em testes) uma instância MCPServer em processo.
    target: StdioServerParameters | str | Any
    allowed_tools: frozenset[str]
    mode: str = "auto"  # "legacy" para servidores feitos com o SDK 1.x


@dataclass(frozen=True)
class ToolInfo:
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool | None


@dataclass
class ServerStatus:
    spec: ServerSpec
    state: ServerState = ServerState.CONNECTING
    error: str | None = None
    tools: list[ToolInfo] = field(default_factory=list)
    ignored_tools: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ToolCallResult:
    """Resultado normalizado de uma chamada MCP."""

    ok: bool
    text: str
    structured: Any = None


class MCPError(RuntimeError):
    """Falha de comunicação ou de execução numa ferramenta MCP (mensagem segura)."""


def _safe_error(exc: BaseException) -> str:
    """Primeira linha útil do erro, sem traceback (pode conter caminhos/ambiente)."""
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return _safe_error(exc.exceptions[0])
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {message[:200]}" if message else type(exc).__name__


class MCPClientManager:
    """Mantém as sessões MCP vivas numa thread de fundo e expõe uma API síncrona."""

    def __init__(self, connect_timeout_s: float = 30.0, call_timeout_s: float = 60.0) -> None:
        self._connect_timeout = connect_timeout_s
        self._call_timeout = call_timeout_s
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="mcp-loop", daemon=True)
        self._thread.start()
        self._clients: dict[str, Client] = {}
        self._stop_events: dict[str, asyncio.Event] = {}
        self._workers: dict[str, asyncio.Future] = {}
        self._status: dict[str, ServerStatus] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ loop
    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _submit(self, coro, timeout: float) -> Any:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout:
            future.cancel()
            raise MCPError(f"Tempo limite excedido ({timeout:.0f}s).") from None

    # -------------------------------------------------------------- conexão
    def connect(self, spec: ServerSpec) -> ServerStatus:
        """Conecta (ou reconecta) um servidor e descobre suas ferramentas.

        Nunca lança exceção: falhas ficam registradas em `ServerStatus`.
        """
        if spec.name in self._workers:
            self.disconnect(spec.name)
        status = ServerStatus(spec=spec)
        with self._lock:
            self._status[spec.name] = status
        ready = threading.Event()
        self._workers[spec.name] = asyncio.run_coroutine_threadsafe(
            self._worker(spec, status, ready), self._loop
        )
        if not ready.wait(self._connect_timeout):
            status.state = ServerState.UNAVAILABLE
            status.error = f"Sem resposta em {self._connect_timeout:.0f}s."
            self.disconnect(spec.name, keep_status=True)
        return status

    async def _worker(self, spec: ServerSpec, status: ServerStatus, ready: threading.Event) -> None:
        stop = asyncio.Event()
        self._stop_events[spec.name] = stop
        try:
            async with Client(
                spec.target, mode=spec.mode, read_timeout_seconds=self._call_timeout
            ) as client:
                listing = await client.list_tools()
                for tool in listing.tools:
                    if tool.name in spec.allowed_tools:
                        status.tools.append(
                            ToolInfo(
                                name=tool.name,
                                description=(tool.description or "").strip(),
                                input_schema=tool.input_schema or {},
                                read_only=tool.annotations.read_only_hint
                                if tool.annotations
                                else None,
                            )
                        )
                    else:
                        status.ignored_tools.append(tool.name)
                missing = spec.allowed_tools - {t.name for t in status.tools}
                if missing:
                    log.warning(
                        "%s: ferramentas esperadas ausentes: %s", spec.name, sorted(missing)
                    )
                self._clients[spec.name] = client
                status.state = ServerState.CONNECTED
                ready.set()
                await stop.wait()
        except Exception as exc:  # falha de conexão/protocolo: registrar e seguir
            status.state = ServerState.UNAVAILABLE
            status.error = _safe_error(exc)
            log.warning("MCP %s indisponível: %s", spec.name, status.error)
        finally:
            self._clients.pop(spec.name, None)
            if status.state == ServerState.CONNECTED:
                status.state = ServerState.STOPPED
            ready.set()

    def disconnect(self, name: str, keep_status: bool = False) -> None:
        stop = self._stop_events.pop(name, None)
        if stop is not None:
            self._loop.call_soon_threadsafe(stop.set)
        worker = self._workers.pop(name, None)
        if worker is not None:
            try:
                worker.result(timeout=10)
            except Exception:  # noqa: BLE001 - encerramento best-effort
                worker.cancel()
        if not keep_status:
            status = self._status.get(name)
            if status and status.state == ServerState.CONNECTED:
                status.state = ServerState.STOPPED

    def shutdown(self) -> None:
        for name in list(self._workers):
            self.disconnect(name)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)

    # ----------------------------------------------------------- consultas
    def status(self) -> Mapping[str, ServerStatus]:
        with self._lock:
            return dict(self._status)

    def is_connected(self, name: str) -> bool:
        return name in self._clients

    def call_tool(
        self, server: str, tool: str, arguments: dict[str, Any] | None = None
    ) -> ToolCallResult:
        """Executa uma ferramenta AUTORIZADA e devolve o resultado normalizado.

        Raises:
            MCPError: servidor desconectado, ferramenta não autorizada, timeout
                ou erro reportado pela própria ferramenta.
        """
        status = self._status.get(server)
        if status is None or server not in self._clients:
            raise MCPError(f"Servidor MCP '{server}' indisponível.")
        if tool not in {t.name for t in status.tools}:
            raise MCPError(f"Ferramenta '{tool}' não autorizada no servidor '{server}'.")
        client = self._clients[server]
        try:
            result = self._submit(client.call_tool(tool, arguments or {}), self._call_timeout + 5)
        except MCPError:
            raise
        except Exception as exc:
            raise MCPError(f"Falha ao chamar {server}.{tool}: {_safe_error(exc)}") from None

        text = "\n".join(getattr(block, "text", "") for block in result.content).strip()
        if result.is_error:
            raise MCPError(f"{server}.{tool} retornou erro: {text[:300] or 'sem detalhes'}")
        structured = result.structured_content
        if structured is None and text[:1] in "{[":
            # Servidores sem output schema costumam devolver JSON apenas como texto.
            try:
                structured = json.loads(text)
            except ValueError:
                structured = None
        return ToolCallResult(ok=True, text=text, structured=structured)
