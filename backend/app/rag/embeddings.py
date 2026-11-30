"""Embeddings (Phase 4).

Dense: fastembed (ONNX) with the model from settings. The spec default
BGE-M3 (~2.3 GB weights, >4 GB runtime RAM) does not fit this VM (measured
free RAM in docs/phase4_report.md), so the configured default is the
multilingual MiniLM (384-dim) that actually runs here. The model is loaded
lazily, once per process.

Sparse: a local hashed TF encoder stored as a Qdrant sparse vector with
server-side IDF — real BM25-style keyword retrieval without extra services.
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache

from app.core.config import get_settings

SPARSE_VOCAB = 2**18
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def sparse_encode(text: str) -> tuple[list[int], list[float]]:
    counts: dict[int, int] = {}
    for tok in tokenize(text):
        idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest()[:8], 16) % SPARSE_VOCAB
        counts[idx] = counts.get(idx, 0) + 1
    indices = sorted(counts)
    values = [1.0 + math.log(counts[i]) for i in indices]
    return indices, values


def _sanitize_proxy_env() -> None:
    """This VM's NO_PROXY contains bracketed IPv6 entries httpx cannot
    parse (same issue handled in app.llm.gateway). Sanitize in-process."""
    import os

    for var in ("NO_PROXY", "no_proxy"):
        value = os.environ.get(var, "")
        if "[" in value:
            os.environ[var] = "localhost,127.0.0.1"


class DenseEmbedder:
    def __init__(self, model_name: str) -> None:
        _sanitize_proxy_env()
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name)
        self.model_name = model_name
        self._dim: int | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = [list(map(float, v)) for v in self._model.embed(texts)]
        if vectors and self._dim is None:
            self._dim = len(vectors[0])
        return vectors

    @property
    def dim(self) -> int:
        if self._dim is None:
            self.embed(["dimension probe"])
        assert self._dim is not None
        return self._dim


@lru_cache
def get_embedder() -> DenseEmbedder:
    return DenseEmbedder(get_settings().embedding_model)
