"""Testes com um banco pequeno em memória: resultado conhecido de antemão."""

import pytest

from store_copilot import database, store_data


@pytest.fixture
def conn():
    conn = database.connect(":memory:")
    database.rebuild(conn)
    conn.executemany(
        "INSERT INTO produtos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            # vendido por kg, estoque em gramas
            (1, "Castanha de caju", "castanhas", "kg", 90.0, 1000, "g", 3000, "Grãos do Vale"),
            (2, "Mel 500g", "embalados", "un", 40.0, 50, "un", 10, "Apiário Florada"),
        ],
    )
    conn.executemany(
        "INSERT INTO vendas (data, produto_id, quantidade, valor) VALUES (?, ?, ?, ?)",
        [
            ("2026-11-24", 1, 0.5, 45.0),
            ("2026-11-25", 1, 0.5, 45.0),
            ("2026-11-24", 2, 1, 40.0),
            ("2026-11-25", 2, 1, 40.0),
            ("2026-11-25", 2, 1, 40.0),
        ],
    )
    yield conn
    conn.close()


def test_reference_date_is_last_sale_day(conn):
    assert store_data.reference_date(conn).isoformat() == "2026-11-25"


def test_coverage_converts_kg_sales_to_grams(conn):
    castanha = next(i for i in store_data.stock_coverage(conn, days=2) if i["nome"] == "Castanha de caju")
    # vendeu 1 kg em 2 dias = 500 g/dia; estoque de 1000 g dura 2 dias
    assert castanha["venda_media_por_dia"] == "500.0 g"
    assert castanha["dias_de_cobertura"] == 2.0
    assert castanha["abaixo_do_minimo"] is True


def test_low_stock_only_returns_products_that_need_restock(conn):
    names = [i["nome"] for i in store_data.low_stock(conn)]
    assert names == ["Castanha de caju"]  # mel: 50 un, vende 1,5/dia = 33 dias


def test_top_sellers_order_changes_with_criteria(conn):
    by_revenue = store_data.top_sellers(conn, days=2, order_by="faturamento")["produtos"]
    by_qty = store_data.top_sellers(conn, days=2, order_by="quantidade")["produtos"]
    assert by_revenue[0]["nome"] == "Mel 500g"  # R$ 120 x R$ 90
    assert by_revenue[0]["faturamento"] == "R$ 120.00"
    assert by_qty[0]["quantidade"] == "3 un"


def test_sales_summary_totals(conn):
    summary = store_data.sales_summary(conn, "2026-11-01", "2026-11-30")
    assert summary["faturamento_total"] == "R$ 210.00"
    assert summary["dias_com_venda"] == 2


@pytest.mark.parametrize(
    "call",
    [
        lambda c: store_data.top_sellers(c, days=500),
        lambda c: store_data.top_sellers(c, order_by="lucro"),
        lambda c: store_data.sales_summary(c, "01/11/2026", "2026-11-30"),
        lambda c: store_data.search_products(c, "   "),
    ],
)
def test_invalid_input_gives_clear_error(conn, call):
    with pytest.raises(ValueError):
        call(conn)
