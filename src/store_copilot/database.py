"""Banco SQLite com os dados estruturados (produtos, vendas) e os chunks.

SQLite é um banco inteiro dentro de um arquivo (data/store.db), já vem
com o Python e não precisa de servidor. Perfeito para começar; se o
projeto crescer, trocar por Postgres é mudar esta camada.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from urllib.parse import quote

import numpy as np

from .documents import Chunk
from .embeddings import from_blob, to_blob

SCHEMA = """
DROP TABLE IF EXISTS vendas;
DROP TABLE IF EXISTS produtos;
DROP TABLE IF EXISTS chunks;
DROP TABLE IF EXISTS chunks_fts;

CREATE TABLE produtos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    categoria TEXT NOT NULL,
    unidade_venda TEXT NOT NULL CHECK (unidade_venda IN ('kg', 'un')),
    preco REAL NOT NULL,
    estoque REAL NOT NULL,
    unidade_estoque TEXT NOT NULL CHECK (unidade_estoque IN ('g', 'un')),
    estoque_minimo REAL NOT NULL,
    fornecedor TEXT NOT NULL
);

CREATE TABLE vendas (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade REAL NOT NULL,
    valor REAL NOT NULL
);
CREATE INDEX idx_vendas_data ON vendas(data);

CREATE TABLE chunks (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    section TEXT NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL  -- vetor de 384 floats (busca por significado)
);

-- FTS5 = índice de texto do SQLite (busca por palavra, ranqueada por BM25).
-- remove_diacritics faz "agua" achar "água".
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    id UNINDEXED, section, text,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""


def connect(path: Path | str, read_only: bool = False) -> sqlite3.Connection:
    """`read_only=True` é para quem só consulta (o servidor MCP).

    Mesmo que um dia alguém escreva uma ferramenta com bug, o banco
    não deixa ela alterar nada. Segurança por camadas.
    """
    if read_only:
        uri = "file:///" + quote(Path(path).resolve().as_posix(), safe="/:") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # linhas acessíveis por nome: row["nome"]
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def rebuild(conn: sqlite3.Connection) -> None:
    """Apaga e recria tudo. Rodar a ingestão 2x dá o mesmo resultado
    (idempotente), então dá para repetir sem medo."""
    conn.executescript(SCHEMA)


def load_csv(conn: sqlite3.Connection, table: str, path: Path) -> int:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    # Os "?" deixam o SQLite escapar os valores (evita SQL injection).
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        [tuple(row[c] for c in columns) for row in rows],
    )
    return len(rows)


def save_chunks(conn: sqlite3.Connection, chunks: list[Chunk], vectors: np.ndarray) -> None:
    conn.executemany(
        "INSERT INTO chunks (id, source, section, text, embedding) VALUES (?, ?, ?, ?, ?)",
        [(c.id, c.source, c.section, c.text, to_blob(v)) for c, v in zip(chunks, vectors)],
    )
    conn.executemany(
        "INSERT INTO chunks_fts (id, section, text) VALUES (?, ?, ?)",
        [(c.id, c.section, c.text) for c in chunks],
    )


def load_chunks(conn: sqlite3.Connection) -> tuple[list[Chunk], np.ndarray]:
    """Todos os chunks e a matriz de vetores, na mesma ordem."""
    rows = conn.execute("SELECT id, source, section, text, embedding FROM chunks ORDER BY rowid").fetchall()
    chunks = [Chunk(r["id"], r["source"], r["section"], r["text"]) for r in rows]
    vectors = np.stack([from_blob(r["embedding"]) for r in rows])
    return chunks, vectors
