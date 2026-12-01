"""Qdrant-backed vector store over policy chunks.

Local mode uses qdrant-client's in-process engine (":memory:"), so no server is
needed. Set QDRANT_URL (+ QDRANT_API_KEY) to use Qdrant Cloud instead; the code
path is identical.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from .. import config
from .chunker import Chunk, load_kb
from .embeddings import make_embedder

log = logging.getLogger(__name__)


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    tiers: list[str]
    score: float

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "text": self.text,
            "tiers": self.tiers,
            "score": round(self.score, 4),
        }


class PolicyStore:
    def __init__(self):
        s = config.settings
        self.embedder = make_embedder(s.embeddings, s.embed_model)
        self.threshold = float(s.retrieval_min_score) if s.retrieval_min_score else self.embedder.default_threshold
        if s.qdrant_url:
            self.client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
            self.mode = "qdrant-remote"
        else:
            self.client = QdrantClient(":memory:")
            self.mode = "qdrant-in-memory"
        self.collection = s.qdrant_collection
        self.chunks: list[Chunk] = []

    def ingest(self) -> int:
        s = config.settings
        chunks = load_kb(s.kb_dir)
        vectors = self.embedder.embed([c.embed_text for c in chunks])
        dim = len(vectors[0])
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
        )
        self.client.upsert(
            self.collection,
            points=[
                qm.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, c.chunk_id)),
                    vector=v,
                    payload=c.to_payload(),
                )
                for c, v in zip(chunks, vectors)
            ],
        )
        self.chunks = chunks
        log.info("ingested %d chunks into %s (%s, %s)", len(chunks), self.collection, self.mode, self.embedder.name)
        return len(chunks)

    def search(self, query: str, top_k: int | None = None, tier: str | None = None) -> tuple[list[Hit], float]:
        t0 = time.perf_counter()
        qv = self.embedder.embed_query(query)
        flt = None
        if tier:
            flt = qm.Filter(must=[qm.FieldCondition(key="tiers", match=qm.MatchAny(any=[tier]))])
        res = self.client.query_points(
            self.collection,
            query=qv,
            limit=top_k or config.settings.retrieval_top_k,
            query_filter=flt,
            with_payload=True,
        ).points
        hits = [
            Hit(
                chunk_id=p.payload["chunk_id"],
                doc_id=p.payload["doc_id"],
                title=p.payload["title"],
                section=p.payload["section"],
                text=p.payload["text"],
                tiers=p.payload.get("tiers", []),
                score=float(p.score),
            )
            for p in res
        ]
        return hits, (time.perf_counter() - t0) * 1000


_store: PolicyStore | None = None


def get_store() -> PolicyStore:
    global _store
    if _store is None:
        _store = PolicyStore()
        _store.ingest()
    return _store


def reset_store() -> None:
    global _store
    _store = None
