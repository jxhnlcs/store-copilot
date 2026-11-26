"""Leitura, limpeza e divisão (chunking) dos documentos da loja.

Por que dividir? O modelo não precisa ler o manual inteiro para responder
"qual o prazo de troca?". Na fase 2 vamos buscar só os pedaços (chunks)
mais parecidos com a pergunta e mandar apenas eles para o Claude.
Pedaço bom = pequeno o bastante para ser específico, grande o bastante
para fazer sentido sozinho.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED = {".md", ".txt", ".pdf"}
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
# Pergunta de FAQ em negrito numa linha só: "**Vocês entregam?**".
# Cada pergunta vira uma seção própria (ver eval do caso cliente-gluten).
FAQ_QUESTION = re.compile(r"^\*\*(.+?\?)\*\*\s*$")


@dataclass(frozen=True)
class Chunk:
    id: str  # identificador estável, ex.: "politica-de-trocas#2"
    source: str  # arquivo de origem, usado depois na citação
    section: str  # caminho de títulos, ex.: "Política de Trocas > Prazo"
    text: str

    @property
    def context_text(self) -> str:
        """Texto que será transformado em embedding na fase 2.

        Um pedaço como "Até 7 dias corridos..." sozinho perde o contexto.
        Colocar a origem e a seção na frente ajuda a busca a achar o
        pedaço certo.
        """
        return f"{self.source} | {self.section}\n\n{self.text}"


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(path)
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    return path.read_text(encoding="utf-8")


def clean(text: str) -> str:
    """Normaliza o que costuma vir sujo de documento real."""
    text = text.replace("\r\n", "\n").replace(" ", " ")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)  # no máximo uma linha em branco
    return text.strip()


def split_sections(text: str, fallback_title: str) -> list[tuple[str, str]]:
    """Divide pelo Markdown: cada título abre uma seção nova.

    Guarda o caminho de títulos (pai > filho) para a seção não perder
    o contexto. Arquivo sem títulos vira uma seção só.
    """
    sections: list[tuple[str, str]] = []
    path: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            sections.append((" > ".join(path) or fallback_title, body))
        buffer.clear()

    for line in text.split("\n"):
        heading, question = HEADING.match(line), FAQ_QUESTION.match(line)
        if heading:
            flush()
            level = len(heading.group(1))
            path[:] = path[: level - 1] + [heading.group(2)]
        elif question:
            # Fica um nível abaixo do título do documento, como um "##".
            flush()
            path[:] = path[:1] + [question.group(1)]
        else:
            buffer.append(line)
    flush()
    return sections


def split_long(text: str, max_chars: int, overlap: int) -> list[str]:
    """Quebra uma seção grande em pedaços, respeitando os parágrafos.

    `overlap` repete os últimos N parágrafos no começo do próximo pedaço,
    para uma informação que cai na divisa não ficar cortada ao meio.
    """
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    pieces: list[str] = []
    current: list[str] = []

    for paragraph in paragraphs:
        candidate = "\n\n".join(current + [paragraph])
        if current and len(candidate) > max_chars:
            pieces.append("\n\n".join(current))
            current = current[-overlap:] if overlap else []
        current.append(paragraph)
    if current:
        pieces.append("\n\n".join(current))
    return pieces


def chunk_document(path: Path, max_chars: int = 800, overlap: int = 1) -> list[Chunk]:
    text = clean(load_text(path))
    title = path.stem.replace("-", " ").capitalize()
    chunks: list[Chunk] = []
    for section, body in split_sections(text, title):
        for piece in split_long(body, max_chars, overlap):
            chunks.append(Chunk(f"{path.stem}#{len(chunks)}", path.name, section, piece))
    return chunks


def load_documents(folder: Path, **options) -> list[Chunk]:
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in SUPPORTED)
    return [chunk for f in files for chunk in chunk_document(f, **options)]
