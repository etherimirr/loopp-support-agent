"""Heading-aware markdown chunker.

Policy docs are short and highly structured: each `##` section is usually one
self-contained rule ("Pro monthly plans", "Lost 2FA device"). So the chunker:

1. Splits on headings and keeps the heading path (doc title > section) as metadata.
2. Packs paragraphs of a section into chunks of at most `max_tokens` (approx),
   never splitting a paragraph unless the paragraph alone is too long.
3. Adds a small overlap (the last sentence of the previous chunk) only when a
   section has to be split, so a rule that spans the boundary stays retrievable.
4. Prefixes each chunk's embedded text with "Title > Section" so the vector
   carries the context that the paragraph itself often omits ("it", "this plan").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

TIER_COMMENT = re.compile(r"<!--\s*tier:\s*([a-z, ]+)\s*-->")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def approx_tokens(text: str) -> int:
    # ~0.75 words per token for English prose; good enough for sizing and cost estimates.
    return max(1, int(len(text.split()) / 0.75))


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    tiers: list[str] = field(default_factory=list)
    updated: str = ""

    @property
    def embed_text(self) -> str:
        return f"{self.title} > {self.section}\n{self.text}"

    def to_payload(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "text": self.text,
            "tiers": self.tiers,
            "updated": self.updated,
        }


def _parse_front_matter(raw: str) -> tuple[dict, str]:
    meta: dict = {}
    if raw.startswith("---"):
        _, fm, body = raw.split("---", 2)
        for line in fm.strip().splitlines():
            k, _, v = line.partition(":")
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                meta[k.strip()] = [x.strip() for x in v[1:-1].split(",") if x.strip()]
            else:
                meta[k.strip()] = v
        return meta, body
    return meta, raw


def _tiers_from_heading(heading: str, doc_tiers: list[str]) -> list[str]:
    """'Pro monthly plans' -> ['pro']; headings that name no tier inherit the doc tiers."""
    named = [t for t in ("free", "pro", "enterprise") if re.search(rf"\b{t}\b", heading.lower())]
    return named or list(doc_tiers)


def chunk_markdown(raw: str, max_tokens: int = 220, fallback_doc_id: str = "doc") -> list[Chunk]:
    meta, body = _parse_front_matter(raw)
    doc_id = meta.get("doc_id", fallback_doc_id)
    title = meta.get("title", doc_id)
    doc_tiers = meta.get("tiers", ["free", "pro", "enterprise"])
    updated = meta.get("updated", "")

    sections: list[tuple[str, list[str], list[str]]] = []  # (heading, paragraphs, tiers)
    heading, paras, tiers = "Overview", [], list(doc_tiers)
    buf: list[str] = []

    def flush_para():
        if buf:
            paras.append(" ".join(s.strip() for s in buf).strip() if not buf[0].lstrip().startswith("- ") else "\n".join(buf).strip())
            buf.clear()

    for line in body.splitlines():
        if line.startswith("# "):
            continue  # doc title, already in metadata
        if line.startswith("## ") or line.startswith("### "):
            flush_para()
            if paras:
                sections.append((heading, paras, tiers))
            heading, paras = line.lstrip("#").strip(), []
            tiers = _tiers_from_heading(heading, doc_tiers)
            continue
        m = TIER_COMMENT.match(line.strip())
        if m:
            tiers = [t.strip() for t in m.group(1).split(",") if t.strip()]
            continue
        if not line.strip():
            flush_para()
        else:
            buf.append(line)
    flush_para()
    if paras:
        sections.append((heading, paras, tiers))

    chunks: list[Chunk] = []
    for heading, paras, tiers in sections:
        if heading == "Overview" and approx_tokens(" ".join(paras)) < 40:
            continue  # one-line intros ("This policy explains...") match everything and answer nothing
        # Bullet lists belong with the sentence that introduces them.
        merged: list[str] = []
        for p in paras:
            if p.lstrip().startswith("- ") and merged:
                merged[-1] = merged[-1] + "\n" + p
            else:
                merged.append(p)
        groups: list[list[str]] = [[]]
        for p in merged:
            cur = groups[-1]
            if cur and approx_tokens(" ".join(cur + [p])) > max_tokens:
                tail = SENT_SPLIT.split(cur[-1])[-1]  # 1-sentence overlap
                groups.append([f"(cont.) {tail}", p])
            else:
                cur.append(p)
        for g in groups:
            if not g:
                continue
            n = len(chunks)
            chunks.append(Chunk(
                chunk_id=f"{doc_id}#{n}",
                doc_id=doc_id,
                title=title,
                section=heading,
                text="\n\n".join(g),
                tiers=tiers,
                updated=updated,
            ))
    return chunks


def load_kb(kb_dir: Path, max_tokens: int = 220) -> list[Chunk]:
    out: list[Chunk] = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        out.extend(chunk_markdown(path.read_text(), max_tokens=max_tokens, fallback_doc_id=path.stem))
    return out
