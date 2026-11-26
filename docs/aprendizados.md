# O que este projeto ensina

Resumo de estudo, fase por fase, com o que vale saber explicar numa entrevista para vagas de
AI Engineer e Forward Deployed Engineer.

## Fase 1: ingestão

- **Chunking**: dividir os documentos em pedaços. A IA não lê o manual inteiro a cada pergunta;
  ela recebe só os 3 ou 4 pedaços mais relevantes.
- **Dividir pela estrutura, não por tamanho fixo**: corte primeiro nos títulos e só depois nos
  parágrafos. Cortar a cada N caracteres parte uma regra ao meio.
- **Sobreposição (overlap)**: repetir o último parágrafo no começo do pedaço seguinte, para nada
  ficar preso na divisa.
- **Contexto no pedaço**: "Até 7 dias corridos" sozinho não diz do que fala. Coloque arquivo e
  seção na frente antes de gerar o embedding.
- **Dado estruturado vai para o banco, não para o RAG**: número se responde com SQL, que é exato.
- **Idempotência e semente fixa**: rodar duas vezes dá o mesmo resultado, o que é essencial para os evals.

## Fase 2: RAG

- **Embedding**: transforma texto em números; frases de sentido parecido ficam perto.
- **Busca híbrida**: por palavra (BM25) acha termos exatos ("Pluxee"); por significado acha
  sinônimos ("devolver" e "troca"). Cada uma erra de um jeito, e juntas erram menos.
- **Reciprocal Rank Fusion**: junta as duas listas usando só a posição de cada item, porque as
  notas estão em escalas diferentes.
- **Citações**: a API devolve o trecho exato que sustenta cada frase. Uma resposta que dá para
  conferir vale mais do que uma resposta bonita.
- **"Não sei" é uma resposta válida**: o prompt proíbe inventar. Errar com confiança é pior que admitir.
- **O custo está na entrada**: são cerca de 2.300 tokens de contexto contra 100 a 400 de resposta.
  Para baratear, mande menos pedaços, e melhores.

## Fase 3: MCP

- **MCP** é um padrão para ligar ferramentas a qualquer IA, como uma porta USB. Escreva o servidor
  uma vez e use no Claude Code, no Claude Desktop ou no seu agente.
- **A descrição da ferramenta é um prompt**: nome, texto e tipos dos parâmetros são o que o modelo
  lê para decidir quando chamar.
- **Valide a entrada e devolva erros legíveis**: quem chama é o modelo. "days precisa estar entre
  1 e 60" faz ele se corrigir sozinho. Vimos isso acontecer de verdade no eval (pediu 365, corrigiu).
- **Segurança em camadas**: o banco é aberto só para leitura, e as ferramentas são marcadas como somente leitura.
- **Saída autoexplicativa**: unidades explícitas ("4200 g", não "4200") e período informado.

## Fase 4: agente

- **O loop**: pergunta mais ferramentas, o modelo pede ferramentas, o código executa, devolve os
  resultados e repete até vir texto. Todo agente é isso.
- **Workflow ou agente**: no workflow o código decide o caminho (previsível e barato); no agente, o
  modelo decide (flexível, mais caro, menos previsível). Use o mais simples que resolve.
- **Traves**: limite de passos, timeout, erros de ferramenta devolvidos marcados como erro.
- **Chamadas em paralelo**: várias ferramentas no mesmo passo, com os resultados voltando numa mensagem só.
- **Cache de prompt**: o começo da conversa se repete a cada passo; com cache, sai por cerca de 10% do preço.
- **Testes com dublês**: teste a lógica do loop sem gastar API. A qualidade se mede nos evals.

## Fase 5: evals (a parte que mais diferencia)

- **Eval = casos + executor + correção.** Correção por código quando dá (ferramentas certas) e
  juiz LLM para texto livre.
- **O juiz é outro modelo** (Sonnet julgando Haiku), com critérios objetivos e saída estruturada (JSON garantido).
- **O juiz também precisa de eval.** A v1 chamou de invenção um detalhe que estava no documento; a
  v2 ficou rigorosa demais. Só lendo os motivos dá para calibrar.
- **Separe gerar de corrigir**: guarde respostas e consultas; reavalie sem rodar o agente de novo.
- **Intervalo de confiança**: com 37 casos, 92% e 97% são quase indistinguíveis. Não chame ruído de melhoria.
- **Mude uma coisa por vez** e explique o mecanismo (a busca passou a achar o trecho), não só o número.
- **A IA não responde igual toda vez**: um caso que falhou numa rodada passou na seguinte.

## Fase 6: produto

- **API com sessões**: cada conversa guarda o histórico para perguntas de acompanhamento.
- **Proteções de custo na demo pública**: limite por IP, orçamento diário, tamanho máximo da
  pergunta. Quem paga a API é você.
- **Mesmo servidor MCP, outro transporte**: stdio no terminal, em memória na API.
- **Medir antes de escolher a hospedagem**: o servidor usa cerca de 710 MB, então planos de 512 MB não servem.
- **Segurança no front**: escape o HTML antes de formatar o texto do modelo.

## Perguntas de entrevista que este projeto responde

- "Como você reduziria alucinação num RAG?" Busca híbrida, chunking pela estrutura, citações,
  prompt que permite "não sei" e evals com casos fora do escopo.
- "Como você sabe que sua mudança melhorou o sistema?" Eval com intervalo de confiança, mesma
  versão de juiz nas duas rodadas e explicação do mecanismo.
- "Como você avalia o avaliador?" Leio os motivos do juiz, comparo com o meu julgamento e
  versiono o juiz, como fiz com v1, v2 e v3.
- "O que é MCP e por que usar?" Um padrão que desacopla as ferramentas do cliente de IA; o mesmo
  servidor serviu ao terminal, à API e ao Claude Code.
- "Quanto custa e como você controla?" Custo por pergunta medido, cache, modelo menor onde dá e
  travas de orçamento na demo.

## Próximos passos para continuar praticando

1. Passar a data de hoje no system prompt e medir no eval (a falha que sobrou).
2. Repetir cada caso 3 vezes para medir o ruído.
3. Trocar SQLite por Postgres + pgvector com Docker.
4. Casos de conversa com várias perguntas seguidas.
5. Publicar a demo e colocar o link no README e no LinkedIn.
