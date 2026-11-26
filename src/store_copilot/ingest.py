"""Ingestão: lê tudo de data/ e monta data/store.db.

Uso:  uv run ingest
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import database
from .documents import load_documents
from .embeddings import embed

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
DB_PATH = DATA / "store.db"


def main() -> None:
    sales_csv = DATA / "raw" / "vendas.csv"
    if not sales_csv.exists():
        raise SystemExit("Falta data/raw/vendas.csv. Rode antes: uv run scripts/generate_sales.py")

    chunks = load_documents(DATA / "docs")
    print(f"Gerando embeddings de {len(chunks)} chunks (na 1ª vez baixa o modelo)...")
    vectors = embed([c.context_text for c in chunks])

    with database.connect(DB_PATH) as conn:  # o "with" faz commit no final
        database.rebuild(conn)
        n_products = database.load_csv(conn, "produtos", DATA / "raw" / "produtos.csv")
        n_sales = database.load_csv(conn, "vendas", sales_csv)
        database.save_chunks(conn, chunks, vectors)

        low_stock = conn.execute(
            "SELECT nome, estoque, estoque_minimo, unidade_estoque FROM produtos "
            "WHERE estoque <= estoque_minimo ORDER BY nome"
        ).fetchall()

    print(f"Banco: {DB_PATH.relative_to(ROOT)}")
    print(f"  {n_products} produtos, {n_sales} vendas, {len(chunks)} chunks\n")

    print("Chunks por documento:")
    for source, count in Counter(c.source for c in chunks).items():
        print(f"  {source}: {count}")

    sizes = [len(c.text) for c in chunks]
    print(f"\nTamanho dos chunks: mín {min(sizes)}, média {sum(sizes) // len(sizes)}, máx {max(sizes)} caracteres")

    print("\nExemplo de chunk (o que a busca vai enxergar):")
    print("  " + chunks[1].context_text.replace("\n", "\n  "))

    print("\nConferência rápida: produtos no estoque mínimo ou abaixo")
    for row in low_stock:
        print(f"  {row['nome']}: {row['estoque']:g} {row['unidade_estoque']} (mínimo {row['estoque_minimo']:g})")


if __name__ == "__main__":
    main()
