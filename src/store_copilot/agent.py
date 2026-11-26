"""O agente: o Claude decide quais ferramentas chamar, em que ordem, e quando parar.

Diferença para a fase 2: lá o NOSSO código decidia o caminho (sempre
buscar documentos, depois responder). Aqui quem decide é o modelo:
para "posso fazer promoção do que está parado?" ele pode chamar
slow_movers, depois search_documents sobre promoções, e só então responder.

O loop é sempre o mesmo, e vale a pena entender cada passo:
  1. manda a conversa + a lista de ferramentas para o Claude
  2. se ele respondeu com texto e parou (end_turn): acabou
  3. se pediu ferramentas (tool_use): executa todas, devolve os resultados
     numa mensagem só e volta para o passo 1

O SDK tem um "tool runner" que faz esse loop sozinho. Aqui escrevemos à
mão para ver (e registrar) cada passo, o que vai ser útil nos evals.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field

import anthropic
import mcp

from .answer import MODEL, PRICE_PER_MTOK

SYSTEM = """Você é o copiloto do Empório Semente, uma loja de produtos naturais a granel.
Quem conversa com você são os funcionários e a gerência da loja.

Use as ferramentas para buscar fatos: regras e procedimentos nos documentos,
números de estoque e vendas nas ferramentas de dados. Não chute números nem regras;
se as ferramentas não trouxerem a informação, diga isso e sugira confirmar com a gerente.

Ao usar um documento, diga de onde veio (arquivo e seção). Ao usar números, diga o período.
Responda em português, direto ao ponto, como um colega experiente da loja."""


@dataclass
class ToolCall:
    name: str
    input: dict
    is_error: bool
    output: str


@dataclass
class AgentResult:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    steps: int = 0  # quantas vezes o Claude foi chamado
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    stopped_early: str | None = None  # motivo, se o loop não terminou normalmente

    @property
    def cost_usd(self) -> float:
        price_in, price_out = PRICE_PER_MTOK
        # Leitura de cache custa ~10% da entrada normal; escrita, ~125%.
        return (
            self.input_tokens * price_in
            + self.cache_read_tokens * price_in * 0.1
            + self.cache_write_tokens * price_in * 1.25
            + self.output_tokens * price_out
        ) / 1_000_000


def mcp_tools_to_claude(tools: list[mcp.types.Tool]) -> list[dict]:
    """O formato do MCP e o da API do Claude são quase iguais:
    nome, descrição e um JSON Schema dos parâmetros."""
    return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema} for t in tools]


def tool_result_text(result: mcp.types.CallToolResult) -> str:
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False)
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


class StoreAgent:
    def __init__(
        self,
        mcp_client: mcp.Client,
        tools: list[dict],
        client: anthropic.AsyncAnthropic | None = None,
        model: str = MODEL,
        max_steps: int = 8,
        on_tool_call: Callable[[ToolCall], None] | None = None,
    ):
        self.mcp = mcp_client
        self.tools = tools
        self.client = client or anthropic.AsyncAnthropic()
        self.model = model
        self.max_steps = max_steps  # trava de segurança contra loop infinito (e conta alta)
        self.on_tool_call = on_tool_call
        self.messages: list[dict] = []  # histórico: permite perguntas de acompanhamento

    async def _run_tool(self, block) -> tuple[dict, ToolCall]:
        try:
            result = await self.mcp.call_tool(block.name, block.input)
            text, is_error = tool_result_text(result), bool(result.is_error)
        except Exception as exc:  # servidor caiu, ferramenta inexistente etc.
            text, is_error = f"Falha ao chamar a ferramenta: {exc}", True
        call = ToolCall(block.name, dict(block.input), is_error, text)
        if self.on_tool_call:
            self.on_tool_call(call)
        # is_error avisa o modelo que deu errado; ele pode tentar de outro jeito.
        return {"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": is_error}, call

    async def ask(self, question: str) -> AgentResult:
        self.messages.append({"role": "user", "content": question})
        result = AgentResult(text="")

        while result.steps < self.max_steps:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=8000,
                system=SYSTEM,
                tools=self.tools,
                messages=self.messages,
                # Cache automático: a cada passo o começo da conversa se repete
                # (ferramentas + system + mensagens anteriores). Com cache, essa
                # parte repetida custa ~10% do preço normal.
                cache_control={"type": "ephemeral"},
            )
            result.steps += 1
            usage = response.usage
            result.input_tokens += usage.input_tokens
            result.output_tokens += usage.output_tokens
            result.cache_read_tokens += usage.cache_read_input_tokens or 0
            result.cache_write_tokens += usage.cache_creation_input_tokens or 0

            # Guarda a resposta INTEIRA (inclusive blocos de raciocínio):
            # a API precisa deles intactos nas próximas chamadas.
            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "tool_use":
                calls = [b for b in response.content if b.type == "tool_use"]
                # Várias ferramentas no mesmo passo rodam em paralelo, e os
                # resultados voltam todos juntos numa única mensagem.
                outcomes = await asyncio.gather(*(self._run_tool(b) for b in calls))
                self.messages.append({"role": "user", "content": [block for block, _ in outcomes]})
                result.tool_calls.extend(call for _, call in outcomes)
                continue

            result.text = "".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "refusal":
                result.stopped_early = "o modelo recusou a pergunta"
            elif response.stop_reason == "max_tokens":
                result.stopped_early = "a resposta passou do limite de tamanho"
            return result

        result.stopped_early = f"atingiu o limite de {self.max_steps} passos"
        result.text = "Não consegui terminar a análise dentro do limite de passos."
        return result
