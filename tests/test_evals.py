from store_copilot.evals import load_cases, tools_ok, wilson


def test_tools_ok_requires_one_tool_from_each_group():
    case = {"tools": [["low_stock", "search_products"], ["search_documents"]]}
    assert tools_ok(case, ["search_products", "search_documents"]) is True
    assert tools_ok(case, ["low_stock"]) is False
    assert tools_ok({"tools": []}, ["low_stock"]) is None


def test_wilson_interval_is_wide_for_few_cases():
    low, high = wilson(28, 35)  # 80%
    assert 0.6 < low < 0.7 and 0.85 < high < 0.95


def test_cases_file_is_valid():
    cases = load_cases(None)
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "ids repetidos"
    for c in cases:
        assert c["question"] and c["expected"] and c["tags"]
