from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path


WORD_PATTERN = re.compile(r"[一-龯ぁ-んァ-ンa-zA-Z0-9_]{2,}")
STOPWORDS = {
    "です",
    "ます",
    "する",
    "して",
    "いる",
    "ある",
    "こと",
    "これ",
    "それ",
    "ため",
    "よう",
    "which",
    "what",
    "about",
}


@dataclass(slots=True)
class KnowledgeChunk:
    source: str
    heading: str
    text: str
    tokens: set[str]


def tokenize(text: str) -> set[str]:
    return {
        token.lower()
        for token in WORD_PATTERN.findall(text)
        if token.lower() not in STOPWORDS
    }


def split_markdown_sections(content: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_heading = "概要"
    buffer: list[str] = []

    for line in content.splitlines():
        if line.startswith("#"):
            if buffer:
                sections.append((current_heading, "\n".join(buffer).strip()))
                buffer = []
            current_heading = line.lstrip("#").strip() or "無題"
            continue
        buffer.append(line)

    if buffer:
        sections.append((current_heading, "\n".join(buffer).strip()))

    return [(heading, body) for heading, body in sections if body]


class LocalKnowledgeBase:
    def __init__(self, knowledge_dir: Path) -> None:
        self.knowledge_dir = knowledge_dir
        self.chunks = self._load_chunks()

    def _load_chunks(self) -> list[KnowledgeChunk]:
        chunks: list[KnowledgeChunk] = []
        for path in sorted(self.knowledge_dir.glob("*.md")):
            content = path.read_text(encoding="utf-8")
            for heading, body in split_markdown_sections(content):
                text = body.strip()
                if not text:
                    continue
                chunks.append(
                    KnowledgeChunk(
                        source=path.name,
                        heading=heading,
                        text=text,
                        tokens=tokenize(f"{heading}\n{text}"),
                    )
                )
        return chunks

    def search(self, query: str, limit: int = 3) -> list[KnowledgeChunk]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        scored: list[tuple[float, KnowledgeChunk]] = []
        for chunk in self.chunks:
            overlap = query_tokens & chunk.tokens
            if not overlap:
                continue
            coverage = len(overlap) / math.sqrt(max(len(chunk.tokens), 1))
            scored.append((coverage, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [chunk for _, chunk in scored[:limit]]

    def format_context(self, query: str, limit: int = 3) -> str:
        chunks = self.search(query, limit=limit)
        if not chunks:
            return ""
        blocks = []
        for chunk in chunks:
            blocks.append(
                f"[{chunk.source} / {chunk.heading}]\n{chunk.text}"
            )
        return "\n\n".join(blocks)
