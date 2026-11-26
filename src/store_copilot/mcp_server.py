"""Servidor MCP do Empório Semente.

MCP (Model Context Protocol) é um padrão para expor ferramentas e dados
a qualquer aplicação de IA. Você escreve o servidor uma vez e ele
funciona no Claude Code, no Claude Desktop, no seu próprio agente
(fase 4) ou em qualquer cliente compatível. É como uma "porta USB"
para a IA conversar com os sistemas do cliente.

Cada ferramenta é uma função Python. O nome, a docstring e os tipos dos
parâmetros viram a descrição que o modelo lê para decidir quando e como
chamar a ferramenta. Por isso a docstring aqui é escrita para o modelo.

Rodar:  uv run store-mcp   (fala via stdin/stdout, quem inicia é o cliente)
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
        "Ferramentas da loja Empório Semente (produtos naturais a granel). "
        "Use search_documents para regras e procedimentos (trocas, caixa, entregas, fornecedores) "
        "e as demais ferramentas para números de estoque e vendas."
    ),
)

# Todas as ferramentas só leem dados. A anotação avisa o cliente disso,
# e ele pode, por exemplo, não pedir confirmação ao usuário para chamá-las.
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


@contextmanager
def _store():
    """Abre o banco só para leitura e traduz erros de validação.

    Por segurança, o MCP esconde do cliente a mensagem de qualquer exceção
    inesperada ("Error executing tool..."). Mas a nossa ValueError é um erro
    previsto e explica o que corrigir, então a convertemos em ToolError,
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
    """Busca nos documentos internos da loja (política de trocas, manual do caixa,
    perguntas frequentes dos clientes, anotações sobre fornecedores).
    Devolve os trechos mais relevantes com arquivo e seção, para citar a fonte."""
    with _store() as conn:
        store_data._check_range("k", k, 1, 8)
        hits = search(conn, question, k=k)
    return [{"fonte": h.chunk.source, "secao": h.chunk.section, "texto": h.chunk.text} for h in hits]


@server.tool(annotations=READ_ONLY)
def search_products(term: str) -> list[dict]:
    """Procura produtos por parte do nome, categoria (castanhas, grãos, farinhas, chás,
    temperos, embalados, refrigerados) ou fornecedor. Devolve preço, estoque atual e mínimo."""
    with _store() as conn:
        return store_data.search_products(conn, term)


@server.tool(annotations=READ_ONLY)
def low_stock(coverage_days: int = 7) -> list[dict]:
    """Lista produtos que precisam de reposição: os que estão no estoque mínimo ou abaixo,
    e os que acabam em até `coverage_days` dias no ritmo de venda das últimas 2 semanas.
    Inclui o fornecedor de cada um."""
    with _store() as conn:
        return store_data.low_stock(conn, coverage_days)


@server.tool(annotations=READ_ONLY)
def top_sellers(days: int = 7, limit: int = 5, order_by: Literal["faturamento", "quantidade"] = "faturamento") -> dict:
    """Produtos mais vendidos nos últimos `days` dias (máximo 60), ordenados por
    faturamento ou quantidade. O período termina no último dia com venda registrada."""
    with _store() as conn:
        return store_data.top_sellers(conn, days, limit, order_by)


@server.tool(annotations=READ_ONLY)
def slow_movers(days: int = 30, limit: int = 5) -> dict:
    """Produtos que menos venderam nos últimos `days` dias, com o valor em dinheiro
    parado no estoque. Útil para decidir promoções."""
    with _store() as conn:
        return store_data.slow_movers(conn, days, limit)


@server.tool(annotations=READ_ONLY)
def sales_summary(start: str, end: str) -> dict:
    """Resumo de vendas entre duas datas (formato AAAA-MM-DD, inclusivas):
    faturamento total, itens vendidos e média por dia."""
    with _store() as conn:
        return store_data.sales_summary(conn, start, end)


def main() -> None:
    server.run()  # transporte padrão: stdio


if __name__ == "__main__":
    main()
