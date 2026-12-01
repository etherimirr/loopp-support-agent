"""Embedding backends.

Default is fastembed (BAAI/bge-small-en-v1.5, 384 dims, runs on CPU via ONNX, no API key).
If the model cannot be downloaded (offline CI, locked-down host) we fall back to a
deterministic hashed TF-IDF style embedding so the app and tests still run.
Each backend carries its own calibrated similarity threshold because cosine scores
are not comparable across embedding spaces.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re

import numpy as np

log = logging.getLogger(__name__)

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an the of to and or for in on at is are be by with from as it this that your you we our can not do does if".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


class HashEmbedder:
    """Feature hashing over stemmed unigrams + bigrams with IDF fitted on the corpus.

    Crude compared to a neural embedder (no synonyms), but deterministic, dependency
    free, and good enough to keep the demo and tests working offline.
    """

    name = "hash-tfidf"
    dim = 2048
    default_threshold = 0.085

    def __init__(self):
        self.idf: dict[str, float] = {}

    @staticmethod
    def _feats(text: str) -> list[str]:
        toks = [_stem(t) for t in TOKEN.findall(text.lower()) if t not in STOP]
        return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]

    def _vec(self, text: str) -> np.ndarray:
        counts: dict[str, int] = {}
        for f in self._feats(text):
            counts[f] = counts.get(f, 0) + 1
        v = np.zeros(self.dim, dtype=np.float32)
        default_idf = max(self.idf.values()) if self.idf else 1.0
        for f, c in counts.items():
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            w = (1 + math.log(c)) * self.idf.get(f, default_idf)
            v[h % self.dim] += w if (h >> 20) & 1 else -w
        n = float(np.linalg.norm(v))
        return v / n if n else v

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Called once with the whole corpus at ingest time: fit IDF first.
        df: dict[str, int] = {}
        for t in texts:
            for f in set(self._feats(t)):
                df[f] = df.get(f, 0) + 1
        n = len(texts)
        self.idf = {f: math.log((n + 1) / (d + 0.5)) for f, d in df.items()}
        return [self._vec(t).tolist() for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text).tolist()


class FastEmbedder:
    name = "fastembed"
    default_threshold = 0.62

    def __init__(self, model: str):
        import os

        from fastembed import TextEmbedding

        self.model_name = model
        self.name = f"fastembed:{model}"
        self._m = TextEmbedding(model, cache_dir=os.getenv("FASTEMBED_CACHE_PATH") or None)
        self.dim = len(next(iter(self._m.embed(["probe"]))))

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._m.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # bge models recommend a query instruction prefix for retrieval.
        return next(iter(self._m.query_embed([text]))).tolist()


def make_embedder(kind: str, model: str):
    if kind == "hash":
        return HashEmbedder()
    try:
        return FastEmbedder(model)
    except Exception as e:  # network/model download failure
        if kind == "fastembed":
            raise
        log.warning("fastembed unavailable (%s); falling back to hashed embeddings", e)
        return HashEmbedder()


