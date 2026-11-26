from store_copilot.retrieval import fts_query, reciprocal_rank_fusion


def test_fts_query_drops_stopwords_and_quotes_terms():
    assert fts_query("Qual é o prazo de troca?") == '"prazo"* OR "troca"*'


def test_fts_query_uses_prefixes_so_plurals_and_variants_match():
    assert fts_query("devolver castanha") == '"devol"* OR "casta"*'


def test_fts_query_neutralizes_operators():
    # sem as aspas, "NOT" e "-" virariam operadores do FTS5
    assert fts_query("whey NOT colágeno-verde") == '"whey"* OR "not"* OR "colág"* OR "verde"*'


def test_rrf_rewards_items_found_by_both_searches():
    scores = reciprocal_rank_fusion([["a", "b", "c"], ["c", "d", "a"]])
    # "a" e "c" aparecem nas duas listas e ficam na frente de "b" e "d"
    top_two = sorted(scores, key=scores.get, reverse=True)[:2]
    assert set(top_two) == {"a", "c"}
