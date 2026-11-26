"""Testa o loop do agente sem gastar API: o Claude e o MCP são "dublês".

Um dublê (fake) devolve respostas roteirizadas. Assim dá para testar a
lógica do loop (executar ferramentas, devolver resultados, parar) de forma
rápida, gratuita e sempre igual. A qualidade das respostas de verdade
fica para os evals.
"""

import asyncio
from types import SimpleNamespace as NS

from store_copilot.agent import StoreAgent


def usage():
    return NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=0, cache_creation_input_tokens=0)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


def text(t):
    return NS(type="text", text=t)


class FakeClaude:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.messages = self  # permite client.messages.create(...)

    async def create(self, **kwargs):
        # copia a lista: o agente continua adicionando mensagens nela depois
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.script.pop(0)


class FakeMCP:
    def __init__(self, fail=()):
        self.called = []
        self.fail = set(fail)

    async def call_tool(self, name, arguments):
        self.called.append(name)
        if name in self.fail:
            return NS(structured_content=None, content=[NS(text="days inválido")], is_error=True)
        return NS(structured_content={"ok": name}, content=[], is_error=False)


def run(agent, question):
    return asyncio.run(agent.ask(question))


def test_runs_parallel_tools_and_returns_results_in_one_message():
    claude = FakeClaude([
        NS(stop_reason="tool_use", usage=usage(), content=[
            tool_use("a", "slow_movers", {}),
            tool_use("b", "search_documents", {"question": "promoção"}),
        ]),
        NS(stop_reason="end_turn", usage=usage(), content=[text("Faça promoção do chá.")]),
    ])
    mcp = FakeMCP()
    result = run(StoreAgent(mcp, tools=[], client=claude), "posso fazer promoção?")

    assert result.text == "Faça promoção do chá."
    assert mcp.called == ["slow_movers", "search_documents"]
    assert result.steps == 2 and result.input_tokens == 200

    # a 2ª chamada ao Claude recebe os dois resultados numa única mensagem
    last_message = claude.calls[1]["messages"][-1]
    assert last_message["role"] == "user"
    assert [b["tool_use_id"] for b in last_message["content"]] == ["a", "b"]


def test_tool_errors_are_sent_back_flagged():
    claude = FakeClaude([
        NS(stop_reason="tool_use", usage=usage(), content=[tool_use("a", "top_sellers", {"days": 500})]),
        NS(stop_reason="end_turn", usage=usage(), content=[text("Corrigi o período.")]),
    ])
    result = run(StoreAgent(FakeMCP(fail={"top_sellers"}), tools=[], client=claude), "mais vendidos?")
    sent = claude.calls[1]["messages"][-1]["content"][0]
    assert sent["is_error"] is True and "inválido" in sent["content"]
    assert result.tool_calls[0].is_error


def test_stops_at_max_steps():
    looping = [NS(stop_reason="tool_use", usage=usage(), content=[tool_use(str(i), "low_stock", {})]) for i in range(5)]
    result = run(StoreAgent(FakeMCP(), tools=[], client=FakeClaude(looping), max_steps=3), "?")
    assert result.steps == 3
    assert result.stopped_early == "atingiu o limite de 3 passos"


def test_keeps_history_for_follow_up_questions():
    claude = FakeClaude([
        NS(stop_reason="end_turn", usage=usage(), content=[text("Castanha de caju.")]),
        NS(stop_reason="end_turn", usage=usage(), content=[text("Grãos do Vale.")]),
    ])
    agent = StoreAgent(FakeMCP(), tools=[], client=claude)
    run(agent, "o que mais vende?")
    run(agent, "e quem fornece?")
    roles = [m["role"] for m in claude.calls[1]["messages"]]
    assert roles == ["user", "assistant", "user"]
