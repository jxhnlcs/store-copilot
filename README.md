# Store Copilot

An AI copilot for the day-to-day operation of a small retail store. Staff ask questions in plain
Portuguese ("can I take back cashews the customer already opened?", "what do I need to restock this
week and when will it arrive?") and get answers grounded in the store's own documents and data,
with the source of every rule and the period of every number.

Built as an end-to-end exercise in the work of a Forward Deployed Engineer: take a customer's messy
documents and spreadsheets, connect them to an LLM safely, and **measure** whether it works.

> The store ("Empório Semente", a natural-foods shop that sells by weight) and all its data are fictional.

## What it does

| Question type | Example | How it is answered |
|---|---|---|
| Store rules | "Can a refrigerated item be returned the next day?" | Hybrid search over internal documents (RAG) |
| Live numbers | "Which product brought in the most revenue this week?" | SQL tools over stock and sales |
| Both | "I want to discount slow movers. What qualifies and what must I tell customers?" | The agent calls both and combines them |
| Out of scope | "What is our profit margin on cashews?" | Says the data is not available instead of guessing |

## Architecture

```mermaid
flowchart LR
    U[Staff: web chat or terminal] --> A[Agent loop<br/>Claude Haiku 5.5]
    A <-->|tool calls| M[MCP server]
    M --> R[search_documents<br/>hybrid RAG]
    M --> S[search_products · low_stock<br/>top_sellers · slow_movers · sales_summary]
    R --> DB[(SQLite<br/>chunks + FTS5 + vectors)]
    S --> DB2[(SQLite<br/>products + sales)]
    E[Eval runner<br/>37 cases] --> A
    E --> J[Judge<br/>Claude Sonnet 5.5]
```

1. **Ingestion** (`ingest.py`, `documents.py`): Markdown, text and PDF documents are cleaned and split
   by heading structure (each FAQ question becomes its own chunk), with paragraph overlap for long
   sections. Products and 60 days of sales are loaded from CSV. Everything lands in one SQLite file.
2. **Retrieval** (`retrieval.py`): BM25 keyword search (SQLite FTS5, accent-insensitive, prefix
   matching as a light stemmer) plus vector search with a local multilingual embedding model
   (fastembed, no per-call cost), merged with Reciprocal Rank Fusion.
3. **MCP server** (`mcp_server.py`): six read-only tools. The same server works over stdio (terminal
   chat, Claude Code, Claude Desktop) and in-process (web API). Validation errors are returned to the
   model with a readable message so it can correct itself.
4. **Agent** (`agent.py`): a hand-written tool-use loop with parallel tool calls, a step limit,
   prompt caching and per-question cost accounting.
5. **Evals** (`evals.py`, `evals/cases.yaml`): 37 cases graded on two axes: right tools (checked in
   code) and right answer (LLM judge with structured output).
6. **Web app** (`api.py`, `static/`): FastAPI + a small chat UI that shows which tools were used and
   what each answer cost, with per-IP rate limiting and a daily spend cap for public demos.

## Results

| Run | Accuracy | 95% CI | Right tools | Agent cost / question | Avg latency |
|---|---|---|---|---|---|
| Baseline | 34/37 (92%) | 79–97% | 100% | $0.0007 | 4.9 s |
| FAQ chunking fix | 36/37 (97%) | 86–100% | 100% | $0.0005 | 4.6 s |

Both rows use the same calibrated judge (v3) over saved answers. Full write-up in
[`evals/RESULTS.md`](evals/RESULTS.md).

### What the evals taught me

- **The first failure was retrieval, not the model.** For "is bulk rice flour safe for a celiac
  customer?", the model honestly said it found no rule, and it was right: the relevant FAQ entry
  never reached it, because the whole FAQ had been split into two large chunks. Splitting on each
  FAQ question moved that passage from outside the top 4 to rank 1 (checked on retrieval alone).
- **The judge needed its own eval.** After the fix, two "new failures" appeared. Reading them showed
  the answers were correct; the judge had flagged a detail that was in the source document as made up,
  because it only saw the expected facts. Version 2 (sees tool outputs, requires a source for
  everything) swung too strict at 76%. Version 3 separates *facts* (need a source) from
  *calculations and recommendations* (fine if consistent with the evidence). The remaining failures,
  read one by one, are real agent mistakes.
- **92% → 97% is within noise.** The confidence intervals overlap almost entirely. The celiac fix is
  real because it is explained mechanically; the rest of the difference is run-to-run variation.
- **Generation and grading are separate steps.** Saving every answer and its tool calls made it
  possible to re-grade both runs with each judge version without re-running (or re-paying for) the agent.

## Design decisions

- **Haiku for the agent, Sonnet for the judge.** The task is short lookups plus light reasoning, and
  Haiku answers in about 5 s for under a tenth of a cent. A different, stronger model judges, because
  a model grading itself tends to be lenient.
- **SQLite instead of Postgres + pgvector.** With 20 chunks, brute-force cosine is instant and the
  whole system is one file. Retrieval sits behind one module, so swapping in pgvector only touches
  `database.py` and `retrieval.py`.
- **Local embeddings.** No API cost per query and no data leaves the machine during indexing.
  The trade-off is quality: the small multilingual model misses some paraphrases, which is why
  keyword search carries weight in the hybrid ranking.
- **"Today" is the last day with sales, not the system clock.** Answers are reproducible, so eval
  numbers do not drift from one day to the next.
- **Read-only by construction.** The MCP server opens the database read-only; a buggy tool cannot
  change data.
- **A hand-written agent loop.** The SDK's tool runner would do this in fewer lines; writing it
  by hand made each step visible and loggable for the evals.

## Running it

Requires [uv](https://docs.astral.sh/uv/) and an Anthropic API key.

```bash
cp .env.example .env                                  # add ANTHROPIC_API_KEY
uv sync
uv run python scripts/generate_sales.py               # fictional sales (fixed seed)
uv run python -m store_copilot.ingest                 # build data/store.db
uv run python -m uvicorn store_copilot.api:app        # web app at http://127.0.0.1:8000
```

Other entry points:

```bash
uv run python -m store_copilot.chat                   # terminal chat with the agent
uv run python -m store_copilot.ask --search-only "..."   # inspect retrieval only, no API call
uv run python scripts/try_mcp.py                      # call the MCP tools as a client would
uv run python -m store_copilot.evals --label my-run   # full eval (~$0.30 per run with the judge)
uv run pytest                                         # 30 tests, no API calls
```

Use the MCP server from Claude Code:

```bash
claude mcp add store-copilot -- uv run --directory /path/to/store-copilot python -m store_copilot.mcp_server
```

### Deploying

The `Dockerfile` builds the database and downloads the embedding model at build time. The server
uses about 710 MB of RAM, so pick an instance with at least 1 GB. `render.yaml` is a ready-made
Render blueprint; set `ANTHROPIC_API_KEY` in the dashboard and `DAILY_BUDGET_USD` to cap demo spend.

## Limitations and next steps

- Rate limits and the spend cap are in memory, so they only hold for a single instance.
- Each eval case is one question; multi-turn conversations are not evaluated yet.
- The agent does not know today's date, which caused the one remaining failure (delivery timing).
- Evals run once per variant; three repetitions per case would separate real gains from noise.

## Project layout

```
data/docs/            internal documents (Markdown, text)
data/raw/             products and sales CSVs
evals/cases.yaml      37 eval cases with expected facts
evals/results/        every run: per-case results, traces and summary
src/store_copilot/    ingestion, retrieval, MCP server, agent, evals, API, UI
tests/                unit tests (fakes for the model and MCP, in-memory DB)
```
