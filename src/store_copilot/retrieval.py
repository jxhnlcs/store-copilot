"""Busca híbrida: por palavra (BM25) + por significado (vetores).

Cada uma erra de um jeito:
- Palavra acha termos exatos ("Pluxee", "relatório Z", "R$ 800"),
  mas não entende sinônimos ("devolver" x "troca").
- Vetor entende sinônimos, mas às vezes ignora o termo exato que importa.
Juntar as duas listas costuma ser melhor que qualquer uma sozinha.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from .database import load_chunks
from .documents import Chunk
from .embeddings import embed

# Palavras tão comuns que só atrapalham a busca por palavra.
STOPWORDS = set(
    "a o e é de do da dos das em no na nos nas um uma uns umas para pra por com sem que "
    "se ao aos à às como qual quais quando onde quem meu minha seu sua ou mais menos "
    "eu você vocês ele ela eles elas isso esse essa este esta tem ter posso pode vou".split()
)


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float  # pontuação combinada (RRF); só serve para ordenar
    keyword_rank: int | None  # posição na busca por palavra (1 = primeiro)
    vector_rank: int | None  # posição na busca por significado


def fts_query(question: str) -> str:
    """Transforma a pergunta numa consulta FTS5 segura.

    Aspas em volta de cada termo evitam que caracteres como - ou : sejam
    lidos como operadores. OR = basta um termo aparecer; o BM25 ranqueia.

    Cada termo vira um prefixo de até 5 letras com * ("radical" bem simples):
    "castanha" acha "castanhas" e "devolver" acha "devolução".
    """
    words = re.findall(r"\w+", question.lower())
    terms = [w for w in words if w not in STOPWORDS and len(w) > 1]
    stems = dict.fromkeys(t[:5] for t in terms)  # dict.fromkeys tira repetidos mantendo a ordem
    return " OR ".join(f'"{s}"*' for s in stems)


def keyword_search(conn: sqlite3.Connection, question: str, k: int) -> list[str]:
    query = fts_query(question)
    if not query:
        return []
    rows = conn.execute(
        "SELECT id FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
        (query, k),
    ).fetchall()
    return [r["id"] for r in rows]


def vector_search(chunks: list[Chunk], vectors, question: str, k: int) -> list[str]:
    # Com 16 chunks, comparar com todos é instantâneo. Com milhões, um índice
    # vetorial (pgvector, por exemplo) faz isso sem olhar um por um.
    similarities = vectors @ embed([question])[0]
    best = similarities.argsort()[::-1][:k]
    return [chunks[i].id for i in best]


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Junta listas ranqueadas sem precisar comparar as notas de cada busca.

    BM25 e cosseno estão em escalas diferentes, então usamos só a posição:
    cada item ganha 1 / (k + posição) em cada lista onde aparece.
    Aparecer bem nas duas listas vale mais que aparecer muito bem em uma só.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (k + position)
    return scores


def search(conn: sqlite3.Connection, question: str, k: int = 4, candidates: int = 10) -> list[Hit]:
    chunks, vectors = load_chunks(conn)
    by_id = {c.id: c for c in chunks}

    by_keyword = keyword_search(conn, question, candidates)
    by_vector = vector_search(chunks, vectors, question, candidates)
    scores = reciprocal_rank_fusion([by_keyword, by_vector])

    def rank(ranking: list[str], item: str) -> int | None:
        return ranking.index(item) + 1 if item in ranking else None

    best = sorted(scores, key=scores.get, reverse=True)[:k]
    return [Hit(by_id[i], scores[i], rank(by_keyword, i), rank(by_vector, i)) for i in best]
