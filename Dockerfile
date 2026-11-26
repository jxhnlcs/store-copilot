FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    FASTEMBED_CACHE_PATH=/app/.models \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    PYTHONUNBUFFERED=1

# Dependências primeiro: esta camada só é refeita quando o uv.lock muda.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project

COPY src ./src
COPY data ./data
RUN uv sync --frozen

# Gera o banco (SQLite + embeddings) e baixa o modelo durante o build,
# para o primeiro visitante não esperar o download.
RUN uv run python -m store_copilot.ingest

EXPOSE 8000
CMD ["sh", "-c", "uv run uvicorn store_copilot.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
