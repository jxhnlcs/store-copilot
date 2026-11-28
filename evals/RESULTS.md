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

## Nota da busca, separada da nota da resposta

Ideia que veio de um comentário no LinkedIn: dar uma nota para a busca e outra para a
resposta, para saber em qual etapa mexer quando algo falha, sem reler tudo.

Os 24 casos que dependem de documento ganharam o campo `passages`: o arquivo e uma frase
do trecho que a busca precisa trazer. A frase é procurada no texto, não no id do chunk,
então a anotação vale para qualquer forma de dividir os documentos. Um teste confere que
cada frase anotada existe de fato no arquivo. Nada disso chama a API.

**No que o agente realmente recebeu** (`retrieval_eval --run`, traces das rodadas salvas):

| Rodada | Agente recebeu o trecho certo | Erros da busca | Erros com o trecho em mãos |
|---|---|---|---|
| Antes | 23/24 (96%) | `cliente-gluten` | `caixa-desconto` |
| Correção do FAQ | 24/24 (100%) | nenhum | `fornecedor-farinha` |

A tabela confirma, sem reler nada, o que levou uma tarde para descobrir na mão: a falha da
celíaca era da busca e a correção do FAQ resolveu. As duas falhas que sobraram são do
modelo (inventou uma exceção ao desconto; não sabe a data de hoje), então mexer na busca
não ajudaria.

**Só a busca, com a pergunta original** (`retrieval_eval`, roda em segundos): 22/24 no
top 4, MRR 0,81. Os dois erros mostram que o agente compensa a busca reescrevendo a pergunta:

- `troca-granel-aberto` ("devolver castanha que já abriu"): o trecho só aparece em 8º,
  porque o documento fala em "troca" e "embalagem aberta". O agente busca com outras
  palavras e acha.
- `combo-promocao-parados`: a regra de queima de estoque vem em 2º, mas a do limite de
  desconto do caixa fica fora do top 10. O agente faz uma busca específica para isso.

Ou seja, a busca sozinha tem um ponto fraco com sinônimos que hoje está escondido pelo
agente. É o primeiro lugar para olhar se trocarmos o modelo por um que reescreva menos.

## Próximas melhorias candidatas

- Saber a data de hoje (passar no system prompt) para perguntas de prazo.
- Repetir cada caso 3 vezes para separar melhora real de ruído.
- Casos de conversa com várias perguntas seguidas (hoje cada caso é uma pergunta isolada).
