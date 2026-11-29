"""Provedor para APIs compatíveis com OpenAI Chat Completions (Groq, xAI, ...).

Responsabilidades:
- Traduzir `ChatMessage`/`ToolSpec` neutros para o formato Chat Completions e de volta.
- Tratar erros por tipo: limite (429) -> tenta o modelo reserva; credencial inválida ->
  erro definitivo; falha de rede -> erro temporário. Mensagens nunca incluem a chave.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import openai

from core.llm.base import ChatMessage, LLMError, LLMResponse, ToolCall, ToolSpec

log = logging.getLogger(__name__)


def _to_api_message(msg: ChatMessage) -> dict[str, Any]:
    if msg.role == "tool":
        return {"role": "tool", "tool_call_id": msg.tool_call_id, "content": msg.content}
    payload: dict[str, Any] = {"role": msg.role, "content": msg.content}
    if msg.tool_calls:
        payload["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in msg.tool_calls
        ]
    return payload


def _to_api_tool(spec: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": spec.parameters,
        },
    }


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        fallback_model: str | None = None,
        temperature: float = 0.1,
        provider_name: str = "openai_compatible",
        timeout_s: float = 60.0,
        client: Any | None = None,  # injetável nos testes
    ) -> None:
        self._client = client or openai.OpenAI(
            api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=2
        )
        self._models = [m for m in (model, fallback_model) if m]
        self._temperature = temperature
        self._provider_name = provider_name

    @property
    def name(self) -> str:
        return f"{self._provider_name}:{self._models[0]}"

    def complete(self, messages: list[ChatMessage], tools: list[ToolSpec]) -> LLMResponse:
        api_messages = [_to_api_message(m) for m in messages]
        api_tools = [_to_api_tool(t) for t in tools] or None
        last_error: LLMError | None = None
        for model in self._models:
            try:
                return self._call(model, api_messages, api_tools)
            except LLMError as exc:
                last_error = exc
                if not exc.retryable:
                    raise
                log.warning("Modelo %s indisponível (%s); tentando reserva.", model, exc)
        assert last_error is not None
        raise last_error

    def _call(
        self, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self._temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            response = self._client.chat.completions.create(**kwargs)
        except openai.AuthenticationError:
            raise LLMError("Chave do modelo de linguagem inválida (LLM_API_KEY).") from None
        except openai.PermissionDeniedError:
            raise LLMError("Sem permissão para usar o modelo configurado.") from None
        except openai.NotFoundError:
            raise LLMError(f"Modelo '{model}' não encontrado no provedor.") from None
        except openai.RateLimitError:
            raise LLMError("Limite de uso do provedor atingido.", retryable=True) from None
        except openai.APITimeoutError:
            raise LLMError("O modelo demorou demais para responder.", retryable=True) from None
        except openai.APIConnectionError:
            raise LLMError("Sem conexão com o provedor do modelo.", retryable=True) from None
        except openai.InternalServerError:
            raise LLMError("O provedor do modelo está instável.", retryable=True) from None
        except openai.BadRequestError as exc:
            # Ex.: o modelo gerou uma chamada de ferramenta malformada. Não expõe o corpo.
            log.warning("BadRequest do provedor: %s", getattr(exc, "code", ""))
            raise LLMError("O provedor rejeitou a requisição.", retryable=True) from None
        except openai.APIStatusError as exc:
            raise LLMError(f"Erro do provedor (HTTP {exc.status_code}).") from None

        choice = response.choices[0].message
        calls = tuple(
            ToolCall(id=c.id, name=c.function.name, arguments=c.function.arguments or "{}")
            for c in (choice.tool_calls or [])
        )
        usage = {}
        if response.usage is not None:
            usage = {
                "prompt_tokens": response.usage.prompt_tokens or 0,
                "completion_tokens": response.usage.completion_tokens or 0,
            }
        return LLMResponse(
            content=(choice.content or "").strip(),
            tool_calls=calls,
            model=response.model or model,
            usage=usage,
        )


def parse_arguments(raw: str) -> dict[str, Any]:
    """JSON de argumentos -> dict (vazio se o modelo mandou string vazia)."""
    if not raw or not raw.strip():
        return {}
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Os argumentos devem ser um objeto JSON.")
    return value
