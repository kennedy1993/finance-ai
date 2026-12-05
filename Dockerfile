# syntax=docker/dockerfile:1
# =============================================================================
# Finance AI — imagem do app Streamlit + servidores MCP (STDIO) no mesmo container
#
# - Streamlit (UI) e as conexões MCP rodam no mesmo processo Python (backend).
# - O servidor MCP oficial da Plaid roda via `uvx` num ambiente isolado com MCP SDK 1.x;
#   ele é pré-instalado no build para o container iniciar sem baixar nada.
# - Nenhuma credencial é copiada para a imagem: use `--env-file .env` na execução.
# =============================================================================
FROM python:3.12-slim

# uv/uvx oficiais (versão fixada para builds reproduzíveis)
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /usr/local/bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/home/app/.cache/uv \
    PATH="/opt/venv/bin:${PATH}"

# Usuário sem privilégios de root
RUN useradd --create-home --uid 10001 app
WORKDIR /app

# 1) Dependências primeiro (camada reaproveitada enquanto pyproject/uv.lock não mudam)
COPY pyproject.toml uv.lock ./
#    (cache temporário: roda como root e não pode sujar o cache do usuário `app`)
RUN UV_CACHE_DIR=/tmp/uv-build-cache uv sync --frozen --no-dev --no-install-project \
    && rm -rf /tmp/uv-build-cache \
    && chown -R app:app /opt/venv

# 2) Código da aplicação
COPY --chown=app:app . .

USER app

# 3) Pré-aquece o ambiente isolado do servidor MCP oficial da Plaid (mesma versão usada
#    em mcp_layer/plaid_client.py). `--help` só valida a instalação; não usa credenciais.
#    `plaid-python` fixado: o pacote não declara versão e a 48.0.0 quebrou o servidor.
RUN uvx --quiet --with "mcp>=1.9,<2" --with "plaid-python==47.0.0" mcp-server-plaid==0.1.0 --help > /dev/null

# 4) Em execução, o uv não consulta o PyPI: usa só o ambiente pré-instalado acima. Assim uma
#    versão nova publicada por terceiros não muda o container — atualizar exige novo build.
ENV UV_OFFLINE=1

EXPOSE 8501

# Porta: 8501 localmente; plataformas como o Render definem a variável PORT.
ENV PORT=8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request,sys; port=os.environ.get('PORT','8501'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/_stcore/health', timeout=4).read()==b'ok' else 1)"

# Forma shell para expandir $PORT; `exec` faz o Streamlit receber os sinais de parada.
CMD exec streamlit run app.py --server.address=0.0.0.0 --server.port="${PORT}" --server.headless=true
