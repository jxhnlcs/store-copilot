"""Conecta no servidor MCP como um cliente faria e testa as ferramentas.

É o que o Claude Code, o Claude Desktop ou o nosso agente (fase 4) fazem
por baixo: iniciam o servidor, perguntam quais ferramentas existem e
chamam as que precisam.

Uso:  uv run scripts/try_mcp.py
"""

import asyncio
import json
import sys

from mcp import Client, StdioServerParameters


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "store_copilot.mcp_server"])
    async with Client(params) as client:
        tools = await client.list_tools()
        print("Ferramentas que o servidor oferece:")
        for tool in tools.tools:
            first_line = (tool.description or "").strip().split("\n")[0]
            print(f"  - {tool.name}: {first_line}")

        calls = [
            ("low_stock", {}),
            ("top_sellers", {"days": 7, "limit": 3}),
            ("search_documents", {"question": "vocês abrem domingo?", "k": 1}),
            ("top_sellers", {"days": 500}),  # entrada inválida de propósito
        ]
        for name, arguments in calls:
            result = await client.call_tool(name, arguments)
            print(f"\n>>> {name}({arguments})  erro={result.is_error}")
            payload = result.structured_content or [c.text for c in result.content if hasattr(c, "text")]
            print(json.dumps(payload, ensure_ascii=False, indent=2)[:900])


if __name__ == "__main__":
    asyncio.run(main())
