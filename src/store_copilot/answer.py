"""Geração: o Claude responde usando só os chunks encontrados.

Este é o "G" do RAG (Retrieval-Augmented Generation). Cada chunk vai
como um bloco "document" com citações ligadas: a API devolve, junto com
o texto, o trecho exato de cada documento que sustenta a resposta.
Isso deixa a resposta verificável, que é o que um cliente quer ver.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import anthropic
from dotenv import load_dotenv

from .retrieval import Hit

load_dotenv()  # lê ANTHROPIC_API_KEY do arquivo .env, se existir

MODEL = os.getenv("STORE_COPILOT_MODEL", "claude-haiku-5-5")
# Preço por 1 milhão de tokens (entrada, saída) do Claude Haiku 5.5, em US$.
PRICE_PER_MTOK = (0.10, 0.50)

SYSTEM = """Você é o assistente interno do Empório Semente, uma loja de produtos naturais.
Quem pergunta são os funcionários da loja (caixa, estoque, gerência).

Responda apenas com base nos documentos fornecidos na mensagem.
Se a resposta não estiver neles, diga claramente que não encontrou nos documentos
e sugira confirmar com a gerente. Nunca invente regra, valor ou prazo.
Responda em português, de forma curta e direta, como um colega experiente explicaria."""


@dataclass
class Citation:
    source: str
    section: str
    quote: str


@dataclass
class Answer:
    text: str
    citations: list[Citation] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cost_usd(self) -> float:
        price_in, price_out = PRICE_PER_MTOK
        return (self.input_tokens * price_in + self.output_tokens * price_out) / 1_000_000


def build_content(question: str, hits: list[Hit]) -> list[dict]:
    """Documentos primeiro, pergunta por último: o modelo lê o material
    antes de saber o que vai ser perguntado, o que costuma dar respostas melhores."""
    documents = [
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": hit.chunk.text},
            "title": f"{hit.chunk.source} | {hit.chunk.section}",
            "citations": {"enabled": True},
        }
        for hit in hits
    ]
    return documents + [{"type": "text", "text": question}]


def answer(question: str, hits: list[Hit], client: anthropic.Anthropic | None = None) -> Answer:
    client = client or anthropic.Anthropic()
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM,
        # Pergunta simples sobre documento curto não precisa pensar muito:
        # esforço baixo = mais rápido e mais barato.
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": build_content(question, hits)}],
    )

    if response.stop_reason == "refusal":
        return Answer("O modelo recusou responder a esta pergunta.")

    parts: list[str] = []
    citations: list[Citation] = []
    for block in response.content:
        if block.type != "text":
            continue  # pula blocos de raciocínio (thinking)
        parts.append(block.text)
        for cite in block.citations or []:
            hit = hits[cite.document_index]
            citation = Citation(hit.chunk.source, hit.chunk.section, cite.cited_text.strip())
            if citation not in citations:
                citations.append(citation)
            parts.append(f" [{citations.index(citation) + 1}]")

    return Answer(
        text="".join(parts).strip(),
        citations=citations,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
