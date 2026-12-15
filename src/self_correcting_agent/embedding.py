# SPDX-License-Identifier: MIT
"""Embeddings with an offline fallback.

The production setup used a local sentence-embedding model (MiniLM, 384 dims).
Tests and quick demos must run without downloading anything, so the default
here is a deterministic hashing embedder over word and character n-grams.
It is crude on purpose: it catches near-duplicates and paraphrases that share
vocabulary, not deep semantics. Swap in `MiniLMEmbedder` when you can.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Iterable, List, Protocol, Sequence

DIM = 384

_WORD = re.compile(r"[A-Za-z0-9']+")
_CJK = re.compile(r"[\u4e00-\u9fff]")


def tokenize(text: str) -> List[str]:
    """Lowercase words; each CJK character is its own token."""
    text = text.lower()
    out = _WORD.findall(text)
    out.extend(_CJK.findall(text))
    return out


def bigrams(text: str) -> set:
    """Character bigrams over the text with whitespace/punctuation removed."""
    t = re.sub(r"[\s\W_]+", "", text.lower())
    if len(t) < 2:
        return {t} if t else set()
    return {t[i : i + 2] for i in range(len(t) - 1)}


def dice(a: str, b: str) -> float:
    """Dice coefficient over character bigrams, in [0, 1]."""
    x, y = bigrams(a), bigrams(b)
    if not x or not y:
        return 0.0
    return 2 * len(x & y) / (len(x) + len(y))


class Embedder(Protocol):
    dim: int

    def embed(self, text: str) -> List[float]: ...


def _bucket(feature: str, dim: int) -> tuple[int, float]:
    h = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    n = int.from_bytes(h, "big")
    return n % dim, 1.0 if (n >> 63) & 1 else -1.0


class HashingEmbedder:
    """Signed feature hashing of words, word bigrams and char trigrams."""

    def __init__(self, dim: int = DIM):
        self.dim = dim

    def _features(self, text: str) -> Iterable[tuple[str, float]]:
        toks = tokenize(text)
        for t in toks:
            yield "w:" + t, 1.0
        for a, b in zip(toks, toks[1:]):
            yield "b:" + a + "_" + b, 0.7
        flat = re.sub(r"\s+", " ", text.lower())
        for i in range(len(flat) - 2):
            yield "c:" + flat[i : i + 3], 0.3

    def embed(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        for feat, w in self._features(text):
            idx, sign = _bucket(feat, self.dim)
            vec[idx] += sign * w
        return _normalize(vec)


class MiniLMEmbedder:
    """Optional: requires `pip install self-correcting-agent[embeddings]`."""

    def __init__(self, name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer  # type: ignore

        self._model = SentenceTransformer(name)
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed(self, text: str) -> List[float]:
        return [float(x) for x in self._model.encode(text, normalize_embeddings=True)]


def get_embedder(prefer: str = "hashing") -> Embedder:
    """Return an embedder. `prefer="minilm"` falls back to hashing if unavailable."""
    if prefer == "minilm":
        try:
            return MiniLMEmbedder()
        except Exception:  # pragma: no cover - depends on optional install
            pass
    return HashingEmbedder()


def _normalize(vec: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(v * v for v in vec))
    if n == 0:
        return list(vec)
    return [v / n for v in vec]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    n = min(len(a), len(b))
    dot = sum(a[i] * b[i] for i in range(n))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
