"""Nota da BUSCA, separada da nota da resposta.

Uma resposta errada pode ter duas causas:
  - a busca não trouxe o trecho certo (o modelo nem tinha como acertar), ou
  - o trecho chegou e o modelo errou mesmo assim.
Com uma nota para cada etapa, dá para saber onde mexer sem reler tudo.

Cada caso de documento em evals/cases.yaml lista em `passages` os trechos que a
busca precisa trazer, como "arquivo: frase do trecho". A frase é procurada no
texto dos chunks, então a anotação continua valendo se a divisão em chunks mudar.

Dois modos, nenhum chama a API:
  uv run python -m store_copilot.retrieval_eval
      busca com a própria pergunta e mede se o trecho veio no top 4 (e em que posição).
      Roda em segundos: dá para usar a cada mudança na busca ou no chunking.
  uv run python -m store_copilot.retrieval_eval --run v1-faq-chunking__juiz-v3
      usa o que o agente REALMENTE recebeu numa rodada salva (ele reescreve a
      pergunta antes de buscar) e cruza com a nota do juiz: busca x resposta.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .ingest import DB_PATH, ROOT

RESULTS = ROOT / "evals" / "results"
K = 4  # quantos trechos o agente recebe por busca (padrão de search_documents)
DEPTH = 10  # até onde procurar a posição, só para diagnóstico


def normalize(text: str) -> str:
    """Ignora maiúsculas, negrito do Markdown e quebras de linha."""
    return " ".join(text.replace("*", "").lower().split())


def parse_passage(spec: str) -> tuple[str, str]:
    source, _, phrase = spec.partition(":")
    if not phrase.strip():
        raise ValueError(f"trecho sem frase: {spec!r} (formato: 'arquivo: frase')")
    return source.strip(), normalize(phrase)


def passage_rank(spec: str, docs: list[tuple[str, str]]) -> int | None:
    """Posição (1 = primeiro) do primeiro documento que contém o trecho, ou None."""
    source, phrase = parse_passage(spec)
    for position, (doc_source, text) in enumerate(docs, start=1):
        if doc_source == source and phrase in normalize(text):
            return position
    return None


def group_rank(group: list[str], docs: list[tuple[str, str]]) -> int | None:
    """Melhor posição entre as alternativas de um grupo."""
    ranks = [r for r in (passage_rank(spec, docs) for spec in group) if r is not None]
    return min(ranks) if ranks else None


def retrieval_ok(case: dict, docs: list[tuple[str, str]]) -> bool | None:
    """Cada grupo precisa de pelo menos um trecho presente. None se o caso não cobra trecho."""
    groups = case.get("passages") or []
    if not groups:
        return None
    return all(group_rank(group, docs) is not None for group in groups)


def docs_from_calls(tool_calls: list[dict]) -> list[tuple[str, str]]:
    """Todos os trechos que as chamadas de search_documents devolveram ao agente."""
    docs = []
    for call in tool_calls:
        if call["name"] != "search_documents" or call.get("is_error"):
            continue
        try:
            payload = json.loads(call["output"])
        except (json.JSONDecodeError, TypeError):
            continue
        items = payload.get("result", payload) if isinstance(payload, dict) else payload
        docs += [(item["fonte"], item["texto"]) for item in items if isinstance(item, dict) and "fonte" in item]
    return docs


def mrr(ranks: list[int | None]) -> float:
    """Mean Reciprocal Rank: 1º lugar vale 1, 2º vale 1/2... ausente vale 0."""
    return sum(1 / r for r in ranks if r) / (len(ranks) or 1)


# ---------------------------------------------------------------- modo 1: só a busca


def offline(cases: list[dict]) -> dict:
    from .database import connect
    from .retrieval import search

    conn = connect(DB_PATH, read_only=True)
    rows = []
    for case in cases:
        hits = search(conn, case["question"], k=DEPTH)
        docs = [(h.chunk.source, h.chunk.text) for h in hits]
        ranks = [group_rank(group, docs) for group in case["passages"]]
        rows.append({"id": case["id"], "ranks": ranks, "ok": all(r is not None and r <= K for r in ranks)})

    all_ranks = [r for row in rows for r in row["ranks"]]
    hit = sum(row["ok"] for row in rows)
    print(f"\n===== Busca com a própria pergunta ({len(rows)} casos com trecho anotado) =====")
    print(f"Trecho certo no top {K}: {hit}/{len(rows)} ({hit / len(rows):.0%})")
    print(f"MRR (posição média do trecho certo): {mrr(all_ranks):.2f}")
    for row in rows:
        if not row["ok"]:
            where = ", ".join(f"{r}º" if r else f"fora do top {DEPTH}" for r in row["ranks"])
            print(f"  ERROU  {row['id']}: posição do trecho: {where}")
    return {"cases": len(rows), "hit_at_k": hit / len(rows), "k": K, "mrr": round(mrr(all_ranks), 3),
            "missed": [row["id"] for row in rows if not row["ok"]]}


# ---------------------------------------------------------------- modo 2: rodada salva


def traces_dir(run: str) -> Path:
    """Rodadas reavaliadas (label__juiz-vN) usam os traces da rodada original."""
    own = RESULTS / run / "traces"
    return own if own.exists() else RESULTS / run.split("__")[0] / "traces"


def from_run(run: str, cases: dict[str, dict]) -> dict:
    rows = [json.loads(line) for line in (RESULTS / run / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    table = {(True, True): [], (True, False): [], (False, True): [], (False, False): []}
    for row in rows:
        case = cases.get(row["id"])
        if not case or not case.get("passages"):
            continue
        trace = json.loads((traces_dir(run) / f"{row['id']}.json").read_text(encoding="utf-8"))
        ok = retrieval_ok(case, docs_from_calls(trace["tool_calls"]))
        table[(ok, row["passed"])].append(row["id"])

    n = sum(len(v) for v in table.values())
    found = len(table[(True, True)]) + len(table[(True, False)])
    print(f"\n===== {run}: busca x resposta ({n} casos com trecho anotado) =====")
    print(f"O agente recebeu o trecho certo em {found}/{n} ({found / (n or 1):.0%})")
    labels = {
        (True, True): "busca ok, resposta ok",
        (True, False): "busca ok, resposta errada  -> mexer no modelo/prompt",
        (False, True): "busca errou, resposta ok   -> conferir: acertou sem a fonte?",
        (False, False): "busca errou, resposta errada -> mexer na busca",
    }
    for key, label in labels.items():
        ids = table[key]
        print(f"  {len(ids):>2}  {label}" + (f": {', '.join(ids)}" if ids and key != (True, True) else ""))
    return {"cases": n, "retrieval_ok_rate": found / (n or 1),
            "table": {labels[k].split("  ")[0].strip(): v for k, v in table.items()}}


def main() -> None:
    from .evals import load_cases

    parser = argparse.ArgumentParser(description="Nota da busca, sem chamar a API.")
    parser.add_argument("--run", nargs="*", help="rodadas salvas para cruzar busca x resposta")
    args = parser.parse_args()
    cases = load_cases(None)
    if args.run:
        by_id = {c["id"]: c for c in cases}
        for run in args.run:
            from_run(run, by_id)
    else:
        offline([c for c in cases if c.get("passages")])


if __name__ == "__main__":
    main()
