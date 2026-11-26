"""Chat no terminal com o agente.

Uso:
  uv run chat                                  (conversa; "sair" para encerrar)
  uv run chat "o que preciso repor essa semana?"   (uma pergunta só)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import anthropic
import mcp
from dotenv import load_dotenv

from .agent import AgentResult, StoreAgent, ToolCall, mcp_tools_to_claude
from .ingest import DB_PATH


def show_tool_call(call: ToolCall) -> None:
    args = json.dumps(call.input, ensure_ascii=False)
    status = "ERRO" if call.is_error else f"{len(call.output)} caracteres"
    print(f"   -> {call.name}({args})  [{status}]")


def show_result(result: AgentResult) -> None:
    print(f"\n{result.text}\n")
    if result.stopped_early:
        print(f"(parou antes: {result.stopped_early})")
    cache = f", {result.cache_read_tokens} do cache" if result.cache_read_tokens else ""
    print(
        f"[{result.steps} chamadas ao modelo, {len(result.tool_calls)} ferramentas, "
        f"{result.input_tokens + result.cache_read_tokens + result.cache_write_tokens} tokens de entrada{cache}, "
        f"{result.output_tokens} de saída, ~US$ {result.cost_usd:.4f}]"
    )


async def run(question: str | None) -> None:
    # O agente inicia o servidor MCP como um processo filho e conversa com ele.
    server = mcp.StdioServerParameters(command=sys.executable, args=["-m", "store_copilot.mcp_server"])
    async with mcp.Client(server) as mcp_client:
        tools = mcp_tools_to_claude((await mcp_client.list_tools()).tools)
        agent = StoreAgent(mcp_client, tools, on_tool_call=show_tool_call)

        questions = [question] if question else None
        while True:
            if questions is not None:
                if not questions:
                    return
                current = questions.pop()
            else:
                current = input("\nVocê: ").strip()
                if current.lower() in {"sair", "exit", "quit", ""}:
                    return
            print(f"Copiloto ({agent.model}) pensando...")
            show_result(await agent.ask(current))


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Converse com o copiloto do Empório Semente.")
    parser.add_argument("question", nargs="?", help="pergunta única (sem ela, abre o chat)")
    args = parser.parse_args()
    if not DB_PATH.exists():
        raise SystemExit("Banco não encontrado. Rode antes: uv run ingest")
    try:
        asyncio.run(run(args.question))
    except anthropic.AuthenticationError:
        raise SystemExit("Chave da API inválida ou ausente. Coloque ANTHROPIC_API_KEY no arquivo .env")
    except KeyboardInterrupt:
        pass
