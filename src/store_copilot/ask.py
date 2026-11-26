"""Linha de comando para perguntar.

Uso:
  uv run ask "qual o prazo de troca?"
  uv run ask --search-only "qual o prazo de troca?"   (sem chamar o Claude)
"""

from __future__ import annotations

import argparse

import anthropic

from . import database
from .answer import MODEL, answer
from .ingest import DB_PATH
from .retrieval import search


def main() -> None:
    parser = argparse.ArgumentParser(description="Pergunte sobre a operação do Empório Semente.")
    parser.add_argument("question")
    parser.add_argument("--search-only", action="store_true", help="mostra só os chunks encontrados")
    parser.add_argument("-k", type=int, default=4, help="quantos chunks mandar para o modelo")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit("Banco não encontrado. Rode antes: uv run ingest")

    with database.connect(DB_PATH) as conn:
        hits = search(conn, args.question, k=args.k)

    print("Chunks encontrados (posição na busca por palavra / por significado):")
    for hit in hits:
        kw = hit.keyword_rank or "-"
        vec = hit.vector_rank or "-"
        print(f"  [{kw:>2} / {vec:>2}] {hit.chunk.source} | {hit.chunk.section}")

    if args.search_only:
        return

    try:
        result = answer(args.question, hits)
    except anthropic.AuthenticationError:
        raise SystemExit("\nChave da API inválida ou ausente. Coloque ANTHROPIC_API_KEY no arquivo .env")
    except anthropic.APIConnectionError:
        raise SystemExit("\nSem conexão com a API do Claude.")

    print(f"\nResposta ({MODEL}):\n{result.text}")
    if result.citations:
        print("\nFontes:")
        for i, c in enumerate(result.citations, start=1):
            print(f'  [{i}] {c.source} | {c.section}: "{c.quote}"')
    print(f"\nTokens: {result.input_tokens} entrada, {result.output_tokens} saída, ~US$ {result.cost_usd:.5f}")


if __name__ == "__main__":
    main()
