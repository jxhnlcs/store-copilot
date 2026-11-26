from store_copilot.documents import clean, split_long, split_sections


def test_clean_removes_extra_blank_lines_and_nbsp():
    assert clean("a b  \r\n\r\n\r\n\r\nc") == "a b\n\nc"


def test_sections_keep_heading_path():
    text = "# Manual\nintro\n## Caixa\nabrir\n### Sangria\nretirar\n## Fechamento\ncontar"
    sections = split_sections(text, "fallback")
    assert sections == [
        ("Manual", "intro"),
        ("Manual > Caixa", "abrir"),
        ("Manual > Caixa > Sangria", "retirar"),
        ("Manual > Fechamento", "contar"),
    ]


def test_each_bold_faq_question_becomes_its_own_section():
    text = "# FAQ\n\n**Vocês entregam?**\nSim.\n\n**Tem sem glúten?**\nPrateleira separada."
    assert split_sections(text, "fallback") == [
        ("FAQ > Vocês entregam?", "Sim."),
        ("FAQ > Tem sem glúten?", "Prateleira separada."),
    ]


def test_text_without_headings_uses_fallback_title():
    assert split_sections("só texto", "Fornecedores") == [("Fornecedores", "só texto")]


def test_split_long_respects_limit_and_overlaps():
    paragraphs = [f"parágrafo {i} " + "x" * 80 for i in range(6)]
    pieces = split_long("\n\n".join(paragraphs), max_chars=250, overlap=1)
    assert len(pieces) > 1
    # o último parágrafo de um pedaço reaparece no começo do próximo
    for before, after in zip(pieces, pieces[1:]):
        assert before.split("\n\n")[-1] == after.split("\n\n")[0]
