"""Servidor MCP do EmpÃ³rio Semente.

MCP (Model Context Protocol) Ã© um padrÃ£o para expor ferramentas e dados
a qualquer aplicaÃ§Ã£o de IA. VocÃª escreve o servidor uma vez e ele
funciona no Claude Code, no Claude Desktop, no seu prÃ³prio agente
(fase 4) ou em qualquer cliente compatÃ­vel. Ã‰ como uma "porta USB"
para a IA conversar com os sistemas do cliente.

Cada ferramenta Ã© uma funÃ§Ã£o Python. O nome, a docstring e os tipos dos
parÃ¢metros viram a descriÃ§Ã£o que o modelo lÃª para decidir quando e como
chamar a ferramenta. Por isso a docstring aqui Ã© escrita para o modelo.

Rodar:  uv run store-mcp   (fala via stdin/stdout, quem inicia Ã© o cliente)
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import database, store_data
from .ingest import DB_PATH
from .retrieval import search

server = MCPServer(
    "emporio-semente",
    instructions=(
        "Ferramentas da loja EmpÃ³rio Semente (produtos naturais a granel). "
        "Use search_documents para regras e procedimentos (trocas, caixa, entregas, fornecedores) "
        "e as demais ferramentas para nÃºmeros de estoque e vendas."
    ),
)

# Todas as ferramentas sÃ³ leem dados. A anotaÃ§Ã£o avisa o cliente disso,
# e ele pode, por exemplo, nÃ£o pedir confirmaÃ§Ã£o ao usuÃ¡rio para chamÃ¡-las.
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


@contextmanager
def _store():
    """Abre o banco sÃ³ para leitura e traduz erros de validaÃ§Ã£o.

    Por seguranÃ§a, o MCP esconde do cliente a mensagem de qualquer exceÃ§Ã£o
    inesperada ("Error executing tool..."). Mas a nossa ValueError Ã© um erro
    previsto e explica o que corrigir, entÃ£o a convertemos em ToolError,
    que chega ao modelo com o texto. Assim ele consegue se corrigir sozinho.
    """
    conn = database.connect(DB_PATH, read_only=True)
    try:
        yield conn
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    finally:
        conn.close()


@server.tool(annotations=READ_ONLY)
def search_documents(question: str, k: int = 4) -> list[dict]:
    """Busca nos documentos internos da loja (polÃ­tica de trocas, manual do caixa,
    perguntas frequentes dos clientes, anotaÃ§Ãµes sobre fornecedores).
    Devolve os trechos mais relevantes com arquivo e seÃ§Ã£o, para citar a fonte."""
    with _store() as conn:
        store_data._check_range("k", k, 1, 8)
        hits = search(conn, question, k=k)
    return [{"fonte": h.chunk.source, "secao": h.chunk.section, "texto": h.chunk.text} for h in hits]


@server.tool(annotations=READ_ONLY)
def search_products(term: str) -> list[dict]:
    """Procura produtos por parte do nome, categoria (castanhas, grÃ£os, farinhas, chÃ¡s,
    temperos, embalados, refrigerados) ou fornecedor. Devolve preÃ§o, estoque atual e mÃ­nimo."""
    with _store() as conn:
        return store_data.search_products(conn, term)


@server.tool(annotations=READ_ONLY)
def low_stock(coverage_days: int = 7) -> list[dict]:
    """Lista produtos que precisam de reposiÃ§Ã£o: os que estÃ£o no estoque mÃ­nimo ou abaixo,
    e os que acabam em atÃ© `coverage_days` dias no ritmo de venda das Ãºltimas 2 semanas.
    Inclui o fornecedor de cada um."""
    with _store() as conn:
        return store_data.low_stock(conn, coverage_days)


@server.tool(annotations=READ_ONLY)
def top_sellers(days: int = 7, limit: int = 5, order_by: Literal["faturamento", "quantidade"] = "faturamento") -> dict:
    """Produtos mais vendidos nos Ãºltimos `days` dias (mÃ¡ximo 60), ordenados por
    faturamento ou quantidade. O perÃ­odo termina no Ãºltimo dia com venda registrada."""
    with _store() as conn:
        return store_data.top_sellers(conn, days, limit, order_by)


@server.tool(annotations=READ_ONLY)
def slow_movers(days: int = 30, limit: int = 5) -> dict:
    """Produtos que menos venderam nos Ãºltimos `days` dias, com o valor em dinheiro
    parado no estoque. Ãštil para decidir promoÃ§Ãµes."""
    with _store() as conn:
        return store_data.slow_movers(conn, days, limit)


@server.tool(annotations=READ_ONLY)
def sales_summary(start: str, end: str) -> dict:
    """Resumo de vendas entre duas datas (formato AAAA-MM-DD, inclusivas):
    faturamento total, itens vendidos e mÃ©dia por dia."""
    with _store() as conn:
        return store_data.sales_summary(conn, start, end)


def main() -> None:
    server.run()  # transporte padrÃ£o: stdio


if __name__ == "__main__":
    main()
