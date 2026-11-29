"""Configuração centralizada da aplicação.

Responsabilidade única: ler variáveis de ambiente (ou `.env` em desenvolvimento),
validá-las com Pydantic e expor um objeto `Settings` imutável para o resto do código.

Regras de segurança aplicadas aqui:
- Credenciais são `SecretStr`: não aparecem em `repr()`, logs ou tracebacks.
- `PLAID_ENV` só aceita "sandbox" — o projeto nunca deve tocar dados reais.
- Nenhum outro módulo lê `os.environ` diretamente; tudo passa por `get_settings()`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Endpoints compatíveis com a API da OpenAI de cada provedor suportado.
# Confirmados novamente na Etapa 5 contra a documentação oficial de cada provedor.
LLM_PROVIDER_BASE_URLS: dict[str, str] = {
    "groq": "https://api.groq.com/openai/v1",
    "xai": "https://api.x.ai/v1",
}

# Ferramentas MCP que o sistema tem permissão de chamar (allowlist).
# Qualquer ferramenta descoberta fora desta lista é ignorada pelo gerenciador MCP.
# Nomes confirmados via `tools/list` na Etapa 3 (scripts/discover_mcp.py).
PLAID_OFFICIAL_ALLOWED_TOOLS: frozenset[str] = frozenset(
    # Fora: get_mock_data_prompt (não usado) e simulate_webhook (efeito colateral).
    {"get_sandbox_access_token", "search_documentation"}
)
FINANCE_DATA_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {"get_item_info", "get_accounts", "get_balances", "get_transactions"}
)
PLUGGY_ALLOWED_TOOLS: frozenset[str] = frozenset(
    # Somente documentação pública. Fora: submit_feedback, execute/create/update/delete_request
    # (chamadas reais à API Pluggy) e todas as ferramentas autenticadas do portal.
    {
        "query",
        "search_docs",
        "search_qa",
        "search_changelog",
        "list_changelog_changes",
        "search_recipes",
        "get_guide",
        "list_guides",
        "get_api_endpoint",
        "list_endpoints",
        "list_specs",
        "search_endpoints",
    }
)


class Settings(BaseSettings):
    """Variáveis de ambiente da aplicação, validadas na inicialização."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # --- Plaid (Sandbox) -------------------------------------------------------
    plaid_client_id: SecretStr | None = None
    plaid_secret: SecretStr | None = None
    plaid_env: Literal["sandbox"] = "sandbox"
    plaid_institution_id: str = "ins_109508"  # "First Platypus Bank" (instituição Sandbox)
    plaid_transactions_days: int = Field(default=180, ge=1, le=730)

    # --- Pluggy MCP (Streamable HTTP) -----------------------------------------
    pluggy_mcp_url: str = "https://mcp.pluggy.ai/mcp"

    # --- Modelo de linguagem (qualquer API compatível com OpenAI) -------------
    llm_provider: Literal["groq", "xai", "openai_compatible"] = "groq"
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None  # obrigatório só para "openai_compatible"
    llm_model: str | None = None
    llm_fallback_model: str | None = None  # usado quando o principal atinge o limite (429)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    llm_max_tool_rounds: int = Field(default=6, ge=1, le=15)
    llm_history_turns: int = Field(default=8, ge=1, le=50)

    # --- MCP: tempos limite ----------------------------------------------------
    mcp_connect_timeout_s: float = Field(default=30.0, gt=0)
    mcp_call_timeout_s: float = Field(default=60.0, gt=0)

    # --- Aplicação -------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- Limites de uso (demonstração pública; 0 = sem limite) -----------------
    max_questions_per_session: int = Field(default=0, ge=0)
    max_questions_per_day: int = Field(default=0, ge=0)

    @field_validator("plaid_env", mode="before")
    @classmethod
    def _only_sandbox(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().lower() != "sandbox":
            raise ValueError("Este projeto aceita apenas PLAID_ENV=sandbox.")
        return value.strip().lower() if isinstance(value, str) else value

    @property
    def resolved_llm_base_url(self) -> str | None:
        """URL base do provedor: explícita em LLM_BASE_URL ou derivada de LLM_PROVIDER."""
        if self.llm_base_url:
            return self.llm_base_url
        return LLM_PROVIDER_BASE_URLS.get(self.llm_provider)

    def missing_plaid(self) -> list[str]:
        """Nomes (nunca valores) das variáveis Plaid ausentes."""
        return [
            name
            for name, value in (
                ("PLAID_CLIENT_ID", self.plaid_client_id),
                ("PLAID_SECRET", self.plaid_secret),
            )
            if value is None or not value.get_secret_value().strip()
        ]

    def missing_llm(self) -> list[str]:
        """Nomes (nunca valores) das variáveis do modelo de linguagem ausentes."""
        missing: list[str] = []
        if self.llm_api_key is None or not self.llm_api_key.get_secret_value().strip():
            missing.append("LLM_API_KEY")
        if not self.llm_model:
            missing.append("LLM_MODEL")
        if not self.resolved_llm_base_url:
            missing.append("LLM_BASE_URL")
        return missing


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Instância única (cacheada) das configurações."""
    return Settings()
