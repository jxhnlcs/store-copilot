<p align="center">
  <img src="docs/images/hero.pt-BR.svg" alt="Store Copilot: um copiloto de IA para uma pequena loja de produtos naturais" width="100%">
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-2e5b3c">
  <img alt="Agente Claude Haiku 5.5" src="https://img.shields.io/badge/agente-Claude%20Haiku%205.5-2e5b3c">
  <img alt="Servidor MCP" src="https://img.shields.io/badge/MCP-servidor-c8693f">
  <img alt="Evals 36 de 37" src="https://img.shields.io/badge/evals-36%2F37-2f86b8">
  <img alt="36 testes" src="https://img.shields.io/badge/testes-36%20passando-5f584c">
</p>

<p align="center"><a href="README.md">English</a> · <b>Português</b></p>

# Store Copilot

Um copiloto de IA para a operação do dia a dia de uma loja pequena. Os funcionários perguntam em
português comum ("posso aceitar a troca de uma castanha que o cliente já abriu?", "o que preciso
repor essa semana e quando chega?") e recebem respostas baseadas nos documentos e nos dados da
própria loja, com a fonte de cada regra e o período de cada número.

Feito como um exercício completo do trabalho de um Forward Deployed Engineer: pegar os documentos e
planilhas bagunçados de um cliente, ligar tudo a um LLM com segurança e **medir** se funciona.

> A loja ("Empório Semente", de produtos naturais vendidos a granel) e todos os seus dados são fictícios.

<p align="center">
  <img src="docs/images/demo-chat.png" alt="O chat web respondendo quais produtos parados entram numa promoção, com uma tabela de produtos, as regras da loja que se aplicam e o custo da resposta" width="78%">
  &nbsp;
  <img src="docs/images/demo-mobile.png" alt="O mesmo chat no celular, com perguntas sugeridas" width="19%">
</p>

## O que ele faz

| Tipo de pergunta | Exemplo | Como é respondida |
|---|---|---|
| Regras da loja | "Dá para trocar um refrigerado no dia seguinte?" | Busca híbrida nos documentos internos (RAG) |
| Números atuais | "Qual produto mais faturou essa semana?" | Ferramentas SQL sobre estoque e vendas |
| Os dois | "Quero fazer promoção do que está parado. O que entra e o que preciso avisar?" | O agente chama as duas e junta |
| Fora do escopo | "Qual a margem de lucro da castanha?" | Diz que o dado não existe em vez de chutar |

### Anatomia de uma resposta

<img src="docs/images/question-flow.pt-BR.svg" alt="Uma pergunta: o agente chama slow_movers e search_documents em paralelo e escreve uma resposta com fontes, em duas chamadas ao modelo, por cerca de um décimo de centavo de dólar" width="100%">

## Arquitetura

<img src="docs/images/architecture.pt-BR.svg" alt="Arquitetura: a cada pergunta (funcionários, loop do agente, servidor MCP, busca híbrida e ferramentas SQL sobre SQLite), na preparação (limpar, dividir e indexar os arquivos do cliente) e no ciclo de qualidade (37 casos de eval, o mesmo agente, um juiz Sonnet, acerto com intervalo de confiança)" width="100%">

1. **Ingestão** (`ingest.py`, `documents.py`): documentos em Markdown, texto e PDF são limpos e
   divididos pela estrutura de títulos (cada pergunta do FAQ vira um chunk próprio), com sobreposição
   de parágrafos nas seções longas. Produtos e 60 dias de vendas vêm de CSV. Tudo vai para um arquivo SQLite.
2. **Busca** (`retrieval.py`): busca por palavra com BM25 (SQLite FTS5, ignorando acentos, com
   prefixos como um radical simples) e busca por significado com um modelo de embeddings multilíngue
   local (fastembed, sem custo por chamada), unidas por Reciprocal Rank Fusion.
3. **Servidor MCP** (`mcp_server.py`): seis ferramentas somente leitura. O mesmo servidor funciona
   via stdio (chat no terminal, Claude Code, Claude Desktop) e dentro do processo (API web). Erros
   de validação voltam ao modelo com uma mensagem legível, para ele se corrigir.
4. **Agente** (`agent.py`): um loop de tool use escrito à mão, com chamadas em paralelo, limite de
   passos, cache de prompt e custo por pergunta.
5. **Evals** (`evals.py`, `retrieval_eval.py`, `evals/cases.yaml`): 37 casos com notas separadas
   para ferramentas certas (conferido por código), trechos certos na busca (conferido por código
   contra trechos anotados à mão) e resposta certa (juiz LLM com saída estruturada). Com notas
   separadas, dá para ver se a falha é da busca ou do modelo.
6. **App web** (`api.py`, `static/`): FastAPI e uma tela de chat que mostra as ferramentas usadas e
   o custo de cada resposta, com limite de perguntas por IP e teto de gasto diário para demos públicas.

## Resultados

<img src="docs/images/evals.pt-BR.svg" alt="Esquerda: com o mesmo juiz, antes 92% (IC 79 a 97) e depois da correção do FAQ 97% (IC 86 a 100). Direita: as mesmas respostas avaliadas pelo juiz v1 (97 e 95), v2 (76 e 86) e v3 (92 e 97)" width="100%">

| Rodada | Acerto | IC 95% | Ferramentas certas | Custo do agente/pergunta | Tempo médio |
|---|---|---|---|---|---|
| Antes | 34/37 (92%) | 79–97% | 100% | US$ 0,0007 | 4,9 s |
| Correção do chunking do FAQ | 36/37 (97%) | 86–100% | 100% | US$ 0,0005 | 4,6 s |

As duas linhas usam o mesmo juiz calibrado (v3) sobre as respostas salvas. Relato completo em
[`evals/RESULTS.md`](evals/RESULTS.md).

### O que os evals me ensinaram

- **A primeira falha foi da busca, não do modelo.** Em "farinha de arroz a granel é segura para
  uma cliente celíaca?", o modelo disse com honestidade que não achou a regra, e estava certo: o
  trecho do FAQ nunca chegou até ele, porque o FAQ inteiro tinha virado dois chunks grandes. Dividir
  por pergunta levou esse trecho de fora do top 4 para o 1º lugar (conferido só na busca).
- **O juiz também precisou de eval.** Depois da correção, apareceram duas "falhas novas". Lendo,
  as respostas estavam certas: o juiz tinha chamado de invenção um detalhe que estava no documento,
  porque só via os fatos esperados. A versão 2 (vê as saídas das ferramentas, exige fonte para tudo)
  ficou rigorosa demais, com 76%. A versão 3 separa *fatos* (precisam de fonte) de *contas e
  recomendações* (valem se forem coerentes com as evidências). As falhas que sobraram, lidas uma a
  uma, são erros reais do agente.
- **92% → 97% está dentro do ruído.** Os intervalos de confiança quase se sobrepõem. A correção da
  celíaca é real porque tem uma explicação mecânica; o resto da diferença é variação entre rodadas.
- **A busca precisa de nota própria.** Com o trecho esperado anotado em cada pergunta de
  documento, uma rodada salva separa as falhas por etapa: a única falha de busca do baseline
  era a da celíaca, e as duas falhas que sobraram tinham o trecho certo em mãos, então são
  erros do modelo. Só a busca, com a pergunta original, acha 22/24 no top 4; o agente esconde
  os dois erros reescrevendo a busca.
- **Gerar e corrigir são etapas separadas.** Guardar cada resposta e as consultas feitas permitiu
  reavaliar as duas rodadas com cada versão do juiz sem rodar (nem pagar) o agente de novo.

## Decisões de projeto

- **Haiku no agente, Sonnet no juiz.** A tarefa é de consultas curtas e raciocínio leve, e o Haiku
  responde em uns 5 s por menos de um décimo de centavo de dólar. Um modelo diferente e mais forte
  julga, porque um modelo avaliando a si mesmo tende a ser condescendente.
- **SQLite em vez de Postgres + pgvector.** Com 20 chunks, comparar com todos é instantâneo e o
  sistema inteiro cabe num arquivo. A busca fica atrás de um módulo, então trocar por pgvector só
  mexe em `database.py` e `retrieval.py`.
- **Embeddings locais.** Sem custo de API por consulta e sem dados saindo da máquina na indexação.
  O preço é a qualidade: o modelo pequeno perde algumas paráfrases, por isso a busca por palavra
  tem peso no ranking híbrido.
- **"Hoje" é o último dia com venda, não o relógio do sistema.** As respostas são reproduzíveis, e
  os números dos evals não mudam de um dia para o outro.
- **Somente leitura por construção.** O servidor MCP abre o banco só para leitura; uma ferramenta
  com bug não consegue alterar dados.
- **Loop do agente escrito à mão.** O tool runner do SDK faria isso em menos linhas; escrever à mão
  deixou cada passo visível e registrável para os evals.

## Como rodar

Precisa do [uv](https://docs.astral.sh/uv/) e de uma chave da API da Anthropic.

```bash
cp .env.example .env                                  # coloque a ANTHROPIC_API_KEY
uv sync
uv run python scripts/generate_sales.py               # vendas fictícias (semente fixa)
uv run python -m store_copilot.ingest                 # gera data/store.db
uv run python -m uvicorn store_copilot.api:app        # app web em http://127.0.0.1:8000
```

Outros comandos:

```bash
uv run python -m store_copilot.chat                   # chat com o agente no terminal
uv run python -m store_copilot.ask --search-only "..."   # só a busca, sem chamar a API
uv run python scripts/try_mcp.py                      # chama as ferramentas MCP como um cliente
uv run python -m store_copilot.evals --label minha-rodada   # eval completo (~US$ 0,30 com o juiz)
uv run python -m store_copilot.retrieval_eval          # só a nota da busca, em segundos, sem API
uv run python -m store_copilot.retrieval_eval --run v1-faq-chunking__juiz-v3   # busca x resposta numa rodada salva
uv run pytest                                         # 36 testes, sem chamar a API
```

Usar o servidor MCP no Claude Code:

```bash
claude mcp add store-copilot -- uv run --directory /caminho/para/store-copilot python -m store_copilot.mcp_server
```

### Publicando

O `Dockerfile` gera o banco e baixa o modelo de embeddings durante o build. O servidor usa cerca de
710 MB de memória, então escolha uma máquina com pelo menos 1 GB.

**Cloudflare (Worker + Container).** Um Worker comum não roda este app (Python com bibliotecas
nativas e ~710 MB de memória), então `cloudflare/worker.ts` é um Worker fino que repassa cada
requisição para um Cloudflare Container construído a partir do mesmo `Dockerfile` (`wrangler.jsonc`).
O Docker precisa estar rodando na sua máquina para o `wrangler deploy` construir a imagem.

```bash
npm install
npx wrangler login
npx wrangler secret put ANTHROPIC_API_KEY
npx wrangler deploy
```

**Render.** O `render.yaml` é um blueprint pronto; coloque a `ANTHROPIC_API_KEY` no painel.
Nos dois casos, `DAILY_BUDGET_USD` limita o gasto da demo.

## Limitações e próximos passos

- Os limites de uso e o teto de gasto ficam em memória, então só valem com uma instância.
- Cada caso de eval é uma pergunta só; conversas com várias perguntas ainda não são avaliadas.
- O agente não sabe a data de hoje, o que causou a única falha restante (prazo de entrega).
- Os evals rodam uma vez por variante; três repetições por caso separariam melhora real de ruído.

## Estrutura do projeto

```
cloudflare/worker.ts  Worker da Cloudflare que repassa as requisições para o container
data/docs/            documentos internos (Markdown, texto)
data/raw/             CSVs de produtos e vendas
evals/cases.yaml      37 casos de eval com os fatos esperados
evals/results/        cada rodada: resultados por caso, traces e resumo
src/store_copilot/    ingestão, busca, servidor MCP, agente, evals, API, tela
tests/                testes unitários (dublês do modelo e do MCP, banco em memória)
docs/aprendizados.md  resumo de estudo do projeto, fase por fase
```
