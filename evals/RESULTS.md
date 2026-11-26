# Resultados dos evals

37 perguntas (18 de documentos, 9 de dados, 6 combinadas, 4 fora do escopo), agente com
Claude Haiku 5.5, juiz Claude Sonnet 5.5. Uma rodada por variante. Rodar:

```
uv run python -m store_copilot.evals --label <nome>
uv run python -m store_copilot.evals --label <nome> --regrade   # só reavaliar respostas salvas
```

## Comparação final (mesmo juiz v3 para as duas rodadas)

| Rodada | Acerto | IC 95% | Ferramentas certas | Custo do agente/pergunta | Tempo médio |
|---|---|---|---|---|---|
| `baseline` | 34/37 (92%) | 79% a 97% | 100% | US$ 0,0007 | 4,9 s |
| `v1-faq-chunking` | 36/37 (97%) | 86% a 100% | 100% | US$ 0,0005 | 4,6 s |

A mudança: cada pergunta em negrito do FAQ virou um chunk próprio (antes o FAQ inteiro virava
2 chunks grandes). Uma rodada completa com o juiz custa cerca de US$ 0,30.

## Como ler esses números

- **A melhoria do caso `cliente-gluten` é real e tem causa conhecida.** Com a mesma consulta que o
  agente fez, o trecho "não garantimos ausência de contaminação cruzada" não aparecia entre os
  4 primeiros antes e passou a aparecer em 1º depois. Isso foi conferido na busca, sem depender do modelo.
- **A diferença no total (92% para 97%) está dentro do ruído.** Os intervalos se sobrepõem quase
  inteiros. As outras falhas do baseline (`dados-mais-parado`, `caixa-desconto`) não têm relação
  com a mudança: são variação do modelo, que não responde igual toda vez.
- Para afirmar uma melhora no total seria preciso mais casos ou várias repetições por caso.

## O juiz também precisou de eval

As mesmas respostas salvas foram reavaliadas com três versões do juiz:

| Juiz | baseline | v1 | Problema encontrado |
|---|---|---|---|
| v1: só via os fatos esperados | 97% | 95% | Reprovou resposta certa por citar detalhe do documento que não estava nos fatos esperados (`troca-prazo`) |
| v2: + saídas das ferramentas, exigia fonte para tudo | 76% | 86% | Reprovou contas e conclusões tiradas dos dados, e informação que estava na descrição das ferramentas |
| v3: + descrições das ferramentas, separa fato de conclusão | 92% | 97% | As falhas restantes, lidas uma a uma, são erros reais do agente |

Lição: sem ler os motivos do juiz, a v1 teria "provado" que a mudança piorou o sistema,
e a v2 teria escondido um sistema bom atrás de uma nota baixa.

## Falhas restantes (juiz v3)

- `v1` `fornecedor-farinha`: afirmou que a entrega "não cai no fim de semana" sem saber a data de hoje.
- `baseline` `dados-mais-parado`: errou o ranking (páprica em 2º, quando é a última da lista).
- `baseline` `caixa-desconto`: inventou que descontos do Semente Amiga e do pote ficam fora do limite de 5%.
- `baseline` `cliente-gluten`: não achou a regra (falha de busca, corrigida na v1).

## Próximas melhorias candidatas

- Saber a data de hoje (passar no system prompt) para perguntas de prazo.
- Repetir cada caso 3 vezes para separar melhora real de ruído.
- Casos de conversa com várias perguntas seguidas (hoje cada caso é uma pergunta isolada).
