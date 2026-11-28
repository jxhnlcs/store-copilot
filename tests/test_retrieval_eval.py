import json

from store_copilot.evals import load_cases
from store_copilot.retrieval_eval import docs_from_calls, mrr, passage_rank, retrieval_ok

DOCS = [
    ("manual-do-caixa.md", "Operador de caixa pode dar até **5% de desconto**."),
    ("faq-clientes.md", "Atenção: não garantimos ausência de\ncontaminação cruzada no granel."),
]


def test_passage_rank_ignores_bold_case_and_line_breaks():
    assert passage_rank("manual-do-caixa.md: até 5% de desconto", DOCS) == 1
    assert passage_rank("faq-clientes.md: Ausência de contaminação cruzada", DOCS) == 2


def test_passage_must_come_from_the_right_file():
    assert passage_rank("politica-de-trocas.md: até 5% de desconto", DOCS) is None


def test_retrieval_ok_needs_one_alternative_from_each_group():
    case = {"passages": [["politica-de-trocas.md: 7 dias", "manual-do-caixa.md: 5% de desconto"],
                         ["faq-clientes.md: contaminação cruzada"]]}
    assert retrieval_ok(case, DOCS) is True
    assert retrieval_ok({"passages": [["faq-clientes.md: Pluxee"]]}, DOCS) is False
    assert retrieval_ok({"passages": []}, DOCS) is None


def test_docs_from_calls_reads_only_successful_searches():
    search = {"name": "search_documents", "is_error": False,
              "output": json.dumps({"result": [{"fonte": "faq-clientes.md", "secao": "x", "texto": "Sodexo/Pluxee ainda não."}]})}
    failed = {**search, "is_error": True}
    other = {"name": "low_stock", "is_error": False, "output": "{}"}
    assert docs_from_calls([search, failed, other]) == [("faq-clientes.md", "Sodexo/Pluxee ainda não.")]


def test_mrr():
    assert mrr([1, 2, None]) == (1 + 0.5) / 3


def test_annotated_passages_exist_in_the_documents():
    """Uma frase com erro de digitação faria a busca 'errar' para sempre."""
    from store_copilot.ingest import ROOT

    files = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "data" / "docs").iterdir()}
    for case in load_cases(None):
        for group in case.get("passages") or []:
            for spec in group:
                source = spec.partition(":")[0].strip()
                assert source in files, f"{case['id']}: arquivo {source} não existe"
                assert passage_rank(spec, [(source, files[source])]) == 1, f"{case['id']}: frase não está em {source}"
