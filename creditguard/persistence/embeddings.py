"""Embedders for semantic evidence retrieval. DIM matches the ``vector(384)`` column (sql/0002_pgvector.sql).

* ``HashingEmbedder`` (default; no network, no model download): signed feature hashing of words, word bigrams and
  character trigrams, L2-normalised. It is a lexical-similarity embedding, not a neural language model, and it is
  labelled ``hashing-384`` wherever it is recorded.
* ``LangChainEmbedder``: any LangChain ``Embeddings`` (for example ``OpenAIEmbeddings(model=
  "text-embedding-3-small", dimensions=384)``), selected with ``EMBEDDING_PROVIDER=openai``. IMPLEMENTED BUT
  UNVERIFIED in the build environment (no package, no key).
"""
from __future__ import annotations

import hashlib
import math
import os
import re

DIM = 384
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


class HashingEmbedder:
    name = "hashing-384"
    dim = DIM

    def _features(self, text: str):
        words = _WORD.findall(text.lower())
        for w in words:
            yield "w:" + w, 1.0
            for i in range(len(w) - 2):
                yield "c:" + w[i:i + 3], 0.25
        for a, b in zip(words, words[1:]):
            yield "b:" + a + " " + b, 0.75

    def embed(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for feat, weight in self._features(text):
            h = hashlib.blake2b(feat.encode(), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            v[idx] += weight if h[4] & 1 else -weight
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class LangChainEmbedder:
    def __init__(self, embeddings, name: str):
        self._e, self.name, self.dim = embeddings, name, DIM

    def embed(self, text: str) -> list[float]:
        return self._e.embed_query(text)

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return self._e.embed_documents(texts)


def build_embedder(provider: str | None = None):
    provider = (provider or os.environ.get("EMBEDDING_PROVIDER") or "hashing").lower()
    if provider == "hashing":
        return HashingEmbedder()
    if provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
        return LangChainEmbedder(OpenAIEmbeddings(model=model, dimensions=DIM), f"openai:{model}:{DIM}")
    raise ValueError(f"unknown EMBEDDING_PROVIDER {provider!r}")


def cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def vector_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
