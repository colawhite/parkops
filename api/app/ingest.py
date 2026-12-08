"""Ingestion job: data/policies/*.md -> chunks table.

Run:  python -m app.ingest ../data/policies

Rules:
- Each file starts with a YAML header (doc_id, effective_date, allowed_roles, ...).
- Split by markdown heading; keep chunks around 300-500 tokens.
- Embed with llm.embed_documents (adds the 'search_document: ' prefix).
- Upsert: running twice must NOT create duplicates.
- Mark older versions of the same policy family as superseded.
"""

import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import llm
from .db import close_pool, connection


@dataclass
class PolicyDoc:
    doc_id: str
    title: str
    effective_date: date
    allowed_roles: list[str]
    body: str
    supersedes: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    doc_id: str
    heading: str | None
    body: str
    effective_date: date
    allowed_roles: list[str]


def parse_policy(text: str) -> PolicyDoc:
    """Parse the '---' YAML header and markdown body of one policy file."""
    if not text.startswith("---"):
        raise ValueError("policy file must start with a '---' YAML header")
    _, header, body = text.split("---", 2)
    meta = yaml.safe_load(header)
    return PolicyDoc(
        doc_id=meta["doc_id"],
        title=meta.get("title", meta["doc_id"]),
        effective_date=meta["effective_date"],
        allowed_roles=list(meta["allowed_roles"]),
        supersedes=list(meta.get("supersedes") or []),
        body=body.strip(),
    )


def approx_tokens(text: str) -> int:
    """Cheap token estimate (~0.75 words per token). Replace if you add a tokenizer."""
    return int(len(text.split()) / 0.75)


_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*\S)\s*$", re.MULTILINE)


def _split_paragraphs(text: str, max_tokens: int) -> list[str]:
    """Pack paragraphs into pieces that stay under max_tokens (a long paragraph stays whole)."""
    pieces: list[str] = []
    current: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        trial = "\n\n".join([*current, para])
        if current and approx_tokens(trial) > max_tokens:
            pieces.append("\n\n".join(current))
            current = [para]
        else:
            current.append(para)
    if current:
        pieces.append("\n\n".join(current))
    return pieces


def chunk_policy(doc: PolicyDoc, max_tokens: int = 500) -> list[Chunk]:
    """One chunk per markdown section (#, ##, ###), split on paragraphs if too long.

    The heading line stays in the chunk text so the embedding and keyword search both see it.
    Sections with no text of their own (for example a title followed straight by a ## section)
    produce no chunk.
    """
    matches = list(_HEADING_RE.finditer(doc.body))
    sections: list[tuple[str | None, str]] = []
    if not matches:
        sections.append((None, doc.body))
    else:
        if doc.body[: matches[0].start()].strip():  # text before the first heading
            sections.append((None, doc.body[: matches[0].start()].strip()))
        for m, nxt in zip(matches, [*matches[1:], None], strict=True):
            end = nxt.start() if nxt else len(doc.body)
            sections.append((m.group(2), doc.body[m.end() : end].strip()))
    chunks: list[Chunk] = []
    for heading, text in sections:
        if not text:
            continue
        for piece in _split_paragraphs(text, max_tokens):
            body = f"{heading}\n{piece}" if heading else piece
            chunks.append(
                Chunk(doc.doc_id, heading or doc.title, body, doc.effective_date, doc.allowed_roles)
            )
    return chunks


def upsert_chunks(chunks: list[Chunk], embeddings: list[list[float]]) -> int:
    """Idempotent write: delete every chunk of each doc_id, then insert, in one transaction."""
    if len(chunks) != len(embeddings):
        raise ValueError("one embedding per chunk")
    doc_ids = sorted({c.doc_id for c in chunks})
    with connection() as conn:
        conn.execute("DELETE FROM chunks WHERE doc_id = ANY(%s)", (doc_ids,))
        for c, vec in zip(chunks, embeddings, strict=True):
            conn.execute(
                "INSERT INTO chunks"
                " (doc_id, heading, body, effective_date, allowed_roles, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (c.doc_id, c.heading, c.body, c.effective_date, c.allowed_roles, vec),
            )
    return len(chunks)


def mark_superseded(docs: list[PolicyDoc]) -> None:
    """Flag every doc_id that another doc lists under `supersedes` (kept, never deleted)."""
    old_ids = sorted({d for doc in docs for d in doc.supersedes})
    if not old_ids:
        return
    with connection() as conn:
        conn.execute("UPDATE chunks SET superseded = true WHERE doc_id = ANY(%s)", (old_ids,))


def run(policy_dir: Path) -> None:
    docs = [parse_policy(p.read_text(encoding="utf-8")) for p in sorted(policy_dir.glob("*.md"))]
    total = 0
    for doc in docs:
        chunks = chunk_policy(doc)
        vectors = llm.embed_documents([c.body for c in chunks])
        total += upsert_chunks(chunks, vectors)
    mark_superseded(docs)
    print(f"ingested {len(docs)} docs, {total} chunks")


if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv) > 1 else "../data/policies"))
    close_pool()
