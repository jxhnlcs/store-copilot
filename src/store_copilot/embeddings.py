"""Embeddings: transformar texto em vetor (uma lista de números).

Textos com significado parecido viram vetores próximos, mesmo sem
palavras em comum: "devolver produto" fica perto de "política de trocas".
O modelo roda na sua máquina (sem custo por chamada) e entende português.
Na primeira vez ele é baixado (~220 MB) e fica em cache.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from fastembed import TextEmbedding

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSIONS = 384


@lru_cache(maxsize=1)
def _model() -> TextEmbedding:
    # lru_cache: carrega o modelo uma vez só, mesmo chamando embed() várias vezes.
    return TextEmbedding(MODEL_NAME)


def embed(texts: list[str]) -> np.ndarray:
    """Devolve uma matriz (len(texts) x 384) com vetores de tamanho 1.

    Com vetores normalizados, o produto escalar (a @ b) é igual à
    similaridade de cosseno: 1 = mesmo sentido, 0 = nada a ver.
    """
    vectors = np.array(list(_model().embed(texts)), dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def to_blob(vector: np.ndarray) -> bytes:
    return vector.astype(np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)
