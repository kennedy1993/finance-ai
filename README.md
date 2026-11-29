# Finance AI — Assistente Financeiro Inteligente com MCP

Assistente financeiro conversacional em **português do Brasil**, construído com **Streamlit**,
**Model Context Protocol (MCP)** e um modelo de linguagem configurável. Ele consulta contas,
saldos e transações de um banco fictício (**Plaid Sandbox**) e responde perguntas como
*"Quanto gastei este mês?"* ou *"Por que o saldo do meu cartão aparece como dívida?"* —
sempre com base nos dados retornados pelas ferramentas, nunca inventando valores.

**Demonstração online:** https://finance-ai-t9q5.onrender.com
(plano gratuito: a primeira abertura após um período sem acesso pode levar ~2–3 minutos)

> **Ambiente de demonstração:** todos os dados bancários são fictícios e provenientes do
> ambiente Sandbox da Plaid. O assistente é somente consulta: não movimenta dinheiro.

## Funcionalidades

| Seção | O que mostra |
|---|---|
| **Dashboard** | Saldo em contas, contas conectadas, despesas e receitas do período, últimas transações, gastos por categoria e evolução no tempo |
| **Assistente financeiro** | Chat em linguagem natural; cada resposta mostra quais ferramentas foram consultadas, além de tabelas e gráficos |
| **Minhas contas** | Instituição e contas agrupadas por natureza (conta bancária, cartão, empréstimo, investimento), com o significado de cada saldo |
| **Transações** | Lista filtrável (tipo, categoria, conta, busca, período), ordenação e exportação CSV |
| **Análise de gastos** | Três padrões de consumo: categorias, estabelecimentos e comportamento no tempo |
| **Configurações** | Status das conexões MCP, ferramentas descobertas e seus schemas, configuração do modelo |

## Arquitetura

```
┌──────────────────────────── Streamlit (app.py, app_pages/, components/) ───────────────────────────┐
│  Dashboard │ Assistente │ Contas │ Transações │ Análise │ Configurações                           │
└───────────────┬──────────────────────────────────────────────┬─────────────────────────────────────┘
                │ pergunta                                     │ dados das telas
┌───────────────▼───────────────┐              ┌───────────────▼──────────────────────┐
│ Camada de IA (core/)          │  ferramentas │ Serviços financeiros (services/)     │
│ ai_agent · tools · prompts    │─────────────▶│ contas · transações · análises       │
│ llm/ (provedor intercambiável)│  de domínio  │ Pydantic + Pandas                    │
└───────────────────────────────┘              └───────────────┬──────────────────────┘
                                               ┌───────────────▼──────────────────────┐
                                               │ Gerenciador MCP (mcp_layer/)         │
                                               │ sessões persistentes · allowlist     │
                                               └───┬─────────────────┬───────────┬────┘
                                          STDIO    │          STDIO  │      HTTP │
                              ┌────────────────────▼──┐ ┌────────────▼─────┐ ┌───▼──────────┐
                              │ mcp-server-plaid      │ │ finance-data     │ │ Pluggy MCP   │
                              │ (oficial: Item        │ │ (próprio: leitura│ │ (docs Open   │
                              │  Sandbox, docs)       │ │  de contas/tx)   │ │  Finance)    │
                              └───────────┬───────────┘ └────────┬─────────┘ └──────────────┘
                                          └────────► Plaid Sandbox API ◄────┘
```

**Por que um servidor MCP próprio (`finance-data`)?** O servidor oficial `mcp-server-plaid`
expõe apenas 4 ferramentas (criar token Sandbox, pesquisar documentação, gerar dados fictícios,
simular webhook) — nenhuma consulta contas, saldos ou transações. O `finance-data` preenche essa
lacuna expondo **somente leituras** da API Plaid via MCP.

### Fluxo de uma pergunta

1. `st.chat_input` recebe a pergunta → `FinancialAgent.respond()`.
2. O agente monta o contexto (prompt de sistema com regras + histórico) e envia ao modelo junto
   com 11 ferramentas de domínio.
3. O modelo escolhe, por exemplo, `gastos_por_categoria(categoria="FOOD_AND_DRINK")`.
4. Os argumentos são validados (Pydantic); o serviço consulta o MCP `finance-data`, que chama a
   Plaid; o Pandas calcula os totais.
5. O resultado (valores formatados, significado e fonte) volta ao modelo, que redige a resposta.
6. A interface exibe o texto, as tabelas/gráficos e o rastro das ferramentas usadas.

## Tecnologias

Python 3.12 · Streamlit · MCP Python SDK 2.x · Plaid (Sandbox) · Pluggy MCP · Pandas · Plotly ·
Pydantic · OpenAI SDK (APIs compatíveis: Groq, xAI) · uv · Docker · pytest · ruff

## Configuração

### 1. Pré-requisitos

- [uv](https://docs.astral.sh/uv/getting-started/installation/) (gerencia Python, dependências e o `uvx`)
- Conta gratuita na [Plaid](https://dashboard.plaid.com/signup) → *Developers → Keys* (client_id e secret **Sandbox**)
- Chave de API de um provedor compatível com OpenAI — padrão: [Groq](https://console.groq.com) (plano gratuito)

### 2. Variáveis de ambiente

```bash
cp .env.example .env   # e preencha os valores
```

| Variável | Descrição |
|---|---|
| `PLAID_CLIENT_ID`, `PLAID_SECRET` | Credenciais Sandbox da Plaid |
| `PLAID_ENV` | Sempre `sandbox` (outros valores são recusados) |
| `PLUGGY_MCP_URL` | `https://mcp.pluggy.ai/mcp` (acesso anônimo à documentação) |
| `LLM_PROVIDER` | `groq`, `xai` ou `openai_compatible` |
| `LLM_API_KEY`, `LLM_MODEL` | Chave e modelo (ex.: `openai/gpt-oss-120b`) |
| `LLM_FALLBACK_MODEL` | Modelo reserva usado quando o principal atinge o limite (429) |
| `MAX_QUESTIONS_PER_SESSION` | Perguntas por visitante (0 = sem limite) |
| `MAX_QUESTIONS_PER_DAY` | Perguntas por dia somando todos os visitantes (0 = sem limite) |

### 3. Executar localmente

```bash
uv sync
uv run streamlit run app.py
```

### 4. Executar com Docker

```bash
docker compose up --build          # http://localhost:8501
FINANCE_AI_PORT=8502 docker compose up --build   # se a porta 8501 estiver ocupada
```

As credenciais são lidas do `.env` **em tempo de execução** e nunca são copiadas para a imagem.
O servidor MCP oficial da Plaid é pré-instalado no build (via `uvx`, em ambiente isolado com
MCP SDK 1.x, pois o pacote `mcp-server-plaid` 0.1.0 não é compatível com o SDK 2.x).

### 5. Deploy no Render (demonstração pública)

O repositório traz um Blueprint ([`render.yaml`](render.yaml)) que cria um Web Service Docker:

1. Em [render.com](https://render.com), entre com o GitHub e clique em **New → Blueprint**.
2. Selecione este repositório; o Render lê o `render.yaml`.
3. Preencha os segredos pedidos (`PLAID_CLIENT_ID`, `PLAID_SECRET`, `LLM_API_KEY`) e confirme.

A imagem escuta na porta definida pela variável `PORT` (o Render usa 10000). Na demonstração
pública ficam ativos os limites de 10 perguntas por visitante e 150 por dia, que protegem a cota
gratuita do provedor de LLM. No plano gratuito o serviço "dorme" após 15 minutos sem acesso e
leva cerca de 1 minuto para acordar; a primeira abertura ainda conecta os servidores MCP e
sincroniza as transações, o que pode levar mais 1–2 minutos com 0,1 CPU. Testado localmente
com os mesmos limites (512 MB, 0,1 CPU): pico de ~330 MB de memória.

### 6. Testes

```bash
uv run pytest      # testes sem rede: LLM e MCP falsos, cálculos conferidos à mão
uv run ruff check .
```

Scripts de evidência com dados reais (exigem `.env`): `scripts/discover_mcp.py`,
`scripts/stage3_evidence.py`, `scripts/stage4_evidence.py`, `scripts/stage5_evidence.py`,
`scripts/stage7_validation.py` (perguntas obrigatórias × gabarito).

## Exemplos de perguntas

- Qual é o meu saldo total?
- Quais contas estão conectadas?
- Quais foram minhas últimas transações?
- Quais são minhas três maiores despesas?
- Qual categoria concentra meus gastos?
- Quanto gastei este mês?
- Quanto gastei com restaurantes?
- Por que o saldo do meu cartão aparece como dívida?
- O que é um Item no Open Finance?

## Regras financeiras aplicadas

- **Convenção Plaid (transações):** valor positivo = saída de dinheiro; negativo = entrada.
- **Gastos = consumo.** Pagamentos de dívida e transferências são saídas, mas reportados à parte.
- **Cartão de crédito:** saldo atual = **dívida**; saldo disponível = **limite livre** (crédito, não dinheiro).
- **Saldo em contas** soma apenas contas bancárias; moedas diferentes nunca são somadas nem convertidas.

## Segurança

- Credenciais apenas em variáveis de ambiente; `.env` fora do Git e da imagem Docker.
- Credenciais nunca são enviadas ao modelo de linguagem, exibidas na interface ou registradas em log.
- O `access_token` da Plaid é passado ao servidor `finance-data` pelo ambiente do subprocesso —
  nunca como argumento de ferramenta.
- Allowlist de ferramentas MCP: das 37 ferramentas da Pluggy, só as 12 de documentação pública
  são liberadas (as que fazem chamadas de escrita na API ficam bloqueadas).
- Argumentos gerados pelo modelo são validados com schemas estritos; nenhuma ferramenta movimenta dinheiro.

## Limitações conhecidas

- A Plaid Sandbox gera ~3 meses de transações sintéticas que **se repetem a cada mês**; não há
  transações de renda (`INCOME`) neste Item.
- Um novo Item Sandbox é criado a cada inicialização do app.
- No plano gratuito do Render, a primeira visita após um período ocioso é lenta (veja o deploy).
- O plano gratuito da Groq tem limites por minuto/dia; o modelo reserva cobre o limite do principal.
- A conexão MCP fica no mesmo processo do Streamlit; para muitos usuários simultâneos, o ideal é
  separar um backend dedicado às conexões MCP.

## Status do projeto

Desenvolvido em etapas (planejamento → ambiente → MCP → dados → agente → interface → validação →
publicação). As 7 perguntas obrigatórias foram validadas contra os dados reais, com gabarito
calculado sem o modelo de linguagem: **7 de 7 corretas** — veja [docs/VALIDACAO.md](docs/VALIDACAO.md).
Aplicação publicada no Render: https://finance-ai-t9q5.onrender.com
