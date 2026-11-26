"""Consultas de estoque e vendas: o que as ferramentas MCP vão chamar.

Ficam separadas do servidor MCP de propósito: aqui é só Python + SQL,
fácil de testar. O servidor (mcp_server.py) é uma casca fina por cima.

Duas regras que valem para qualquer ferramenta que uma IA vai chamar:
1. Validar a entrada. Quem chama é o modelo, e ele pode mandar "dias=500".
   Uma mensagem de erro clara faz o modelo corrigir e tentar de novo.
2. Devolver dados prontos para ler: unidades explícitas, números
   arredondados, nada de "4200" sem dizer se é grama ou quilo.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

MAX_DAYS = 60
ORDER_OPTIONS = {"faturamento", "quantidade"}


def reference_date(conn: sqlite3.Connection) -> date:
    """O "hoje" da análise é o último dia com venda registrada.

    Usar a data real do computador faria os resultados mudarem a cada dia
    (e os evals quebrarem). Ancorar nos dados deixa tudo reprodutível.
    """
    (last,) = conn.execute("SELECT MAX(data) FROM vendas").fetchone()
    return date.fromisoformat(last)


def _check_range(name: str, value: int, low: int, high: int) -> None:
    if not low <= value <= high:
        raise ValueError(f"{name} precisa estar entre {low} e {high} (recebi {value}).")


def _window(conn: sqlite3.Connection, days: int) -> tuple[str, str]:
    end = reference_date(conn)
    start = end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


# Venda por peso é registrada em kg, mas o estoque é contado em gramas.
# Esta expressão SQL converte a quantidade vendida para a unidade do estoque.
SOLD_IN_STOCK_UNIT = "v.quantidade * CASE WHEN p.unidade_venda = 'kg' AND p.unidade_estoque = 'g' THEN 1000 ELSE 1 END"


def search_products(conn: sqlite3.Connection, term: str) -> list[dict]:
    term = term.strip()
    if not term:
        raise ValueError("Informe parte do nome, categoria ou fornecedor.")
    like = f"%{term}%"
    rows = conn.execute(
        """SELECT id, nome, categoria, preco, unidade_venda, estoque, unidade_estoque,
                  estoque_minimo, fornecedor
           FROM produtos
           WHERE nome LIKE ? OR categoria LIKE ? OR fornecedor LIKE ?
           ORDER BY nome""",
        (like, like, like),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "nome": r["nome"],
            "categoria": r["categoria"],
            "preco": f"R$ {r['preco']:.2f}/{r['unidade_venda']}",
            "estoque": f"{r['estoque']:g} {r['unidade_estoque']}",
            "estoque_minimo": f"{r['estoque_minimo']:g} {r['unidade_estoque']}",
            "fornecedor": r["fornecedor"],
        }
        for r in rows
    ]


def stock_coverage(conn: sqlite3.Connection, days: int = 14) -> list[dict]:
    """Para cada produto: quanto vende por dia e para quantos dias o estoque dura."""
    _check_range("days", days, 1, MAX_DAYS)
    start, end = _window(conn, days)
    # Dias com a loja aberta no período (domingo não conta).
    (open_days,) = conn.execute(
        "SELECT COUNT(DISTINCT data) FROM vendas WHERE data BETWEEN ? AND ?", (start, end)
    ).fetchone()
    rows = conn.execute(
        f"""SELECT p.nome, p.estoque, p.unidade_estoque, p.estoque_minimo, p.fornecedor,
                   COALESCE(SUM({SOLD_IN_STOCK_UNIT}), 0) AS vendido
            FROM produtos p
            LEFT JOIN vendas v ON v.produto_id = p.id AND v.data BETWEEN ? AND ?
            GROUP BY p.id""",
        (start, end),
    ).fetchall()

    result = []
    for r in rows:
        per_day = r["vendido"] / open_days if open_days else 0
        coverage = r["estoque"] / per_day if per_day else None
        result.append(
            {
                "nome": r["nome"],
                "estoque": f"{r['estoque']:g} {r['unidade_estoque']}",
                "estoque_minimo": f"{r['estoque_minimo']:g} {r['unidade_estoque']}",
                "abaixo_do_minimo": r["estoque"] <= r["estoque_minimo"],
                "venda_media_por_dia": f"{per_day:.1f} {r['unidade_estoque']}",
                "dias_de_cobertura": round(coverage, 1) if coverage is not None else None,
                "fornecedor": r["fornecedor"],
            }
        )
    return result


def low_stock(conn: sqlite3.Connection, coverage_days: int = 7) -> list[dict]:
    """Produtos no mínimo ou que acabam em até `coverage_days` dias."""
    _check_range("coverage_days", coverage_days, 1, MAX_DAYS)
    items = [
        item
        for item in stock_coverage(conn)
        if item["abaixo_do_minimo"]
        or (item["dias_de_cobertura"] is not None and item["dias_de_cobertura"] <= coverage_days)
    ]
    return sorted(items, key=lambda i: i["dias_de_cobertura"] if i["dias_de_cobertura"] is not None else 1e9)


def top_sellers(conn: sqlite3.Connection, days: int = 7, limit: int = 5, order_by: str = "faturamento") -> dict:
    _check_range("days", days, 1, MAX_DAYS)
    _check_range("limit", limit, 1, 20)
    if order_by not in ORDER_OPTIONS:
        raise ValueError(f"order_by precisa ser um de {sorted(ORDER_OPTIONS)}.")
    start, end = _window(conn, days)
    column = "faturamento" if order_by == "faturamento" else "quantidade"
    rows = conn.execute(
        f"""SELECT p.nome, p.unidade_venda, SUM(v.quantidade) AS quantidade, SUM(v.valor) AS faturamento
            FROM vendas v JOIN produtos p ON p.id = v.produto_id
            WHERE v.data BETWEEN ? AND ?
            GROUP BY p.id ORDER BY {column} DESC LIMIT ?""",
        (start, end, limit),
    ).fetchall()
    return {
        "periodo": f"{start} a {end}",
        "produtos": [
            {
                "nome": r["nome"],
                "quantidade": f"{r['quantidade']:.2f} {r['unidade_venda']}".replace(".00 un", " un"),
                "faturamento": f"R$ {r['faturamento']:.2f}",
            }
            for r in rows
        ],
    }


def slow_movers(conn: sqlite3.Connection, days: int = 30, limit: int = 5) -> dict:
    """Produtos que menos faturaram, com o dinheiro parado no estoque."""
    _check_range("days", days, 1, MAX_DAYS)
    _check_range("limit", limit, 1, 20)
    start, end = _window(conn, days)
    rows = conn.execute(
        """SELECT p.nome, p.estoque, p.unidade_estoque, p.preco, p.unidade_venda,
                  COALESCE(SUM(v.valor), 0) AS faturamento
           FROM produtos p
           LEFT JOIN vendas v ON v.produto_id = p.id AND v.data BETWEEN ? AND ?
           GROUP BY p.id ORDER BY faturamento ASC LIMIT ?""",
        (start, end, limit),
    ).fetchall()
    produtos = []
    for r in rows:
        factor = 1000 if r["unidade_venda"] == "kg" and r["unidade_estoque"] == "g" else 1
        produtos.append(
            {
                "nome": r["nome"],
                "faturamento_no_periodo": f"R$ {r['faturamento']:.2f}",
                "estoque": f"{r['estoque']:g} {r['unidade_estoque']}",
                "valor_parado_em_estoque": f"R$ {r['estoque'] / factor * r['preco']:.2f}",
            }
        )
    return {"periodo": f"{start} a {end}", "produtos": produtos}


def sales_summary(conn: sqlite3.Connection, start: str, end: str) -> dict:
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise ValueError("Use datas no formato AAAA-MM-DD, ex.: 2026-11-01.") from None
    if first > last:
        raise ValueError("A data inicial é depois da final.")
    row = conn.execute(
        """SELECT COUNT(*) AS itens, COALESCE(SUM(valor), 0) AS total, COUNT(DISTINCT data) AS dias
           FROM vendas WHERE data BETWEEN ? AND ?""",
        (start, end),
    ).fetchone()
    days = row["dias"] or 0
    return {
        "periodo": f"{start} a {end}",
        "dias_com_venda": days,
        "itens_vendidos": row["itens"],
        "faturamento_total": f"R$ {row['total']:.2f}",
        "faturamento_medio_por_dia": f"R$ {row['total'] / days:.2f}" if days else "R$ 0.00",
        "dados_disponiveis_ate": reference_date(conn).isoformat(),
    }
