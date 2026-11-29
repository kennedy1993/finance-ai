"""Testes das regras de configuração e segurança."""

import pytest
from pydantic import ValidationError

from config.settings import Settings


def make(**overrides) -> Settings:
    # _env_file=None: os testes não dependem do `.env` local do desenvolvedor.
    return Settings(_env_file=None, **overrides)


def test_secrets_do_not_leak_in_repr():
    s = make(plaid_client_id="id-123", plaid_secret="super-secreto", llm_api_key="chave-xyz")
    text = repr(s) + str(s.model_dump())
    for secret in ("id-123", "super-secreto", "chave-xyz"):
        assert secret not in text


@pytest.mark.parametrize("env", ["production", "development", "PRODUCTION"])
def test_only_sandbox_is_accepted(env):
    with pytest.raises(ValidationError):
        make(plaid_env=env)


def test_sandbox_is_normalized():
    assert make(plaid_env=" Sandbox ").plaid_env == "sandbox"


def test_missing_lists_names_only():
    s = make()
    assert s.missing_plaid() == ["PLAID_CLIENT_ID", "PLAID_SECRET"]
    assert s.missing_llm() == ["LLM_API_KEY", "LLM_MODEL"]


def test_blank_values_count_as_missing():
    assert make(plaid_client_id="  ", plaid_secret="x").missing_plaid() == ["PLAID_CLIENT_ID"]


def test_base_url_derived_from_provider():
    assert make(llm_provider="groq").resolved_llm_base_url == "https://api.groq.com/openai/v1"
    assert make(llm_provider="xai").resolved_llm_base_url == "https://api.x.ai/v1"


def test_openai_compatible_requires_base_url():
    s = make(llm_provider="openai_compatible", llm_api_key="k", llm_model="m")
    assert s.missing_llm() == ["LLM_BASE_URL"]
    s2 = make(
        llm_provider="openai_compatible",
        llm_api_key="k",
        llm_model="m",
        llm_base_url="http://localhost:11434/v1",
    )
    assert s2.missing_llm() == []
