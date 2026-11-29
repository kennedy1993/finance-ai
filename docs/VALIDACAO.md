# Validação das perguntas obrigatórias (Etapa 7)

Data: 29/11/2026 · Modelo: `openai/gpt-oss-120b` (Groq) · Dados: Plaid Sandbox via MCP `finance-data`

## Método

O script [`scripts/stage7_validation.py`](../scripts/stage7_validation.py) faz duas coisas para
cada pergunta:

1. **Resposta do agente:** LLM real, ferramentas de domínio e servidores MCP, numa conversa nova
   (uma pergunta não influencia a outra).
2. **Gabarito:** calculado direto dos serviços (Pandas sobre os dados do MCP), **sem passar pelo
   modelo**. A resposta só é aceita se os valores coincidirem com o gabarito.

```bash
uv run python scripts/stage7_validation.py
```

## Resultado

| # | Pergunta | Ferramenta escolhida pelo agente | Gabarito | Resultado |
|---|---|---|---|---|
| 1 | Qual é o meu saldo total? | `obter_resumo_saldos` | Saldo atual em contas US$ 62.589,00; disponível US$ 61.569,00 | ✅ Valores iguais; dívida de cartão não somada ao saldo |
| 2 | Quais contas estão conectadas? | `obter_contas` | 14 contas (6 bancárias, 2 cartões, 4 empréstimos, 2 investimentos) | ✅ 14 contas, com saldos e significado de cada um |
| 3 | Quais foram minhas últimas transações? | `listar_transacoes` | 25/11 United Airlines 500,00 · 23/11 Uber 6,33 · 20/11 Tectra 500,00 · 19/11 KFC 500,00 · 19/11 Madison Bicycle 500,00 | ✅ Mesma ordem e valores; tipos (despesa, pagamento de dívida, transferência, estorno) separados |
| 4 | Quais são minhas três maiores despesas? | `maiores_despesas(n=3)` | United Airlines, Tectra Inc e KFC (US$ 500,00 cada) + 9 empatadas | ✅ As três corretas e o aviso de 9 despesas empatadas fora da lista |
| 5 | Qual categoria concentra meus gastos? | `gastos_por_categoria` | Alimentação US$ 1.548,99 (23,51% de US$ 6.587,88) | ✅ Categoria, valor e percentual corretos |
| 6 | Quanto gastei no período selecionado? | `resumo_do_periodo` | US$ 6.587,88 em 30 despesas de consumo (06/09 a 25/11/2026) | ✅ Valor e período corretos; pagamentos de dívida e transferências fora do consumo |
| 7 | Por que o saldo do meu cartão aparece como dívida? | `obter_contas` | Plaid Credit Card: dívida 410,00, disponível não informado · Business Credit Card: dívida 5.020,00, limite livre 4.980,00 | ✅ Explicação correta (atual = dívida, disponível = limite livre); não inventou o valor ausente |

**7 de 7 respostas corresponderam aos dados retornados pelas ferramentas.**

## Observações

- **"Período selecionado" no chat:** o assistente não lê o filtro de período da barra lateral.
  Sem datas na pergunta, ele usa todo o período disponível e informa qual foi; com datas
  ("quanto gastei em outubro?"), ele filtra o intervalo pedido.
- **Dados Sandbox:** a Plaid gera ~3 meses de transações que se repetem a cada mês e não há
  receitas (`INCOME`) neste Item; datas acompanham o dia em que o Item é criado.
- **Versão publicada:** o app no Render usa o mesmo código e o mesmo tipo de Item Sandbox; os
  valores do painel publicado coincidem com os desta validação.

## Problemas encontrados e corrigidos durante a validação do agente (Etapa 5)

1. Saldo **atual** chamado de "disponível".
2. Empates resolvidos de forma não determinística (resposta mudava entre execuções).
3. Limite de crédito derivado/inventado quando a Plaid não informa.
4. "Restaurantes" respondido com toda a categoria Alimentação.
5. Datas de janelas de comparação inventadas.
6. Dados parciais logo após criar o Item (sincronização ainda em andamento).
7. Quantidade `n` omitida em "maiores despesas".
8. Marcas de citação `【】` vazando para a resposta.
9. Erro 400 do provedor com campos opcionais nulos no schema das ferramentas.
