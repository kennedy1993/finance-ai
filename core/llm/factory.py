"""Cria o provedor de LLM a partir das configurações (único ponto que escolhe a classe)."""

from __future__ import annotations

from config.settings import Settings
from core.llm.base import LLMError, LLMProvider
from core.llm.openai_compatible import OpenAICompatibleProvider


def build_provider(settings: Settings) -> LLMProvider:
    missing = settings.missing_llm()
    if missing:
        raise LLMError(f"Configuração do modelo incompleta: {', '.join(missing)}.")
    # groq, xai e openai_compatible falam o mesmo protocolo (Chat Completions).
    return OpenAICompatibleProvider(
        api_key=settings.llm_api_key.get_secret_value(),  # type: ignore[union-attr]
        base_url=settings.resolved_llm_base_url,  # type: ignore[arg-type]
        model=settings.llm_model,  # type: ignore[arg-type]
        fallback_model=settings.llm_fallback_model,
        temperature=settings.llm_temperature,
        provider_name=settings.llm_provider,
    )
