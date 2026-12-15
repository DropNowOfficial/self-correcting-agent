# SPDX-License-Identifier: MIT
"""Memory retrieval scoring.

    score = 0.45 * relevance + 0.30 * recency + 0.25 * importance

- relevance: cosine similarity between query and item vectors (clamped at 0)
- recency:   exponential decay with a 72 hour half-life
- importance: stored per item in [0, 1] (lessons carry their own importance)

The top-k is then re-ranked with MMR (maximal marginal relevance) so the brief
does not contain five paraphrases of the same thing. Lessons live in the same
index as ordinary memories, so a correction is retrieved by the same mechanism
as any other piece of context.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .embedding import Embedder, cosine, get_embedder
from .ledger import Ledger

W_RELEVANCE = 0.45
W_RECENCY = 0.30
W_IMPORTANCE = 0.25
HALF_LIFE_HOURS = 72.0
MMR_LAMBDA = 0.7


@dataclass
class MemoryItem:
    text: str
    kind: str = "observation"  # observation | reflection | lesson | note
    created_at: str = ""
    importance: float = 0.5
    key: str = ""  # stable key so re-indexing is idempotent (e.g. "lesson:7")
    vector: List[float] = field(default_factory=list, repr=False)


@dataclass
class Scored:
    item: MemoryItem
    score: float
    relevance: float
    recency: float


def recency_score(created_at: str, now: datetime, half_life_hours: float = HALF_LIFE_HOURS) -> float:
    if not created_at:
        return 0.0
    age_h = max(0.0, (now - datetime.fromisoformat(created_at)).total_seconds() / 3600.0)
    return 0.5 ** (age_h / half_life_hours)


class MemoryStore:
    def __init__(self, path: str | Path | None = None, embedder: Optional[Embedder] = None):
        self.embedder = embedder or get_embedder()
        self.path = Path(path) if path else None
        self.items: List[MemoryItem] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists():
                self._load()

    # Vectors are not persisted: they are cheap to recompute and the file stays
    # human-readable and diff-able.
    def _load(self) -> None:
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                it = MemoryItem(**d)
                it.vector = self.embedder.embed(it.text)
                self.items.append(it)

    def _persist(self, item: MemoryItem) -> None:
        if self.path:
            d = {k: v for k, v in item.__dict__.items() if k != "vector"}
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")

    def add(
        self,
        text: str,
        *,
        kind: str = "observation",
        importance: float = 0.5,
        now: Optional[datetime] = None,
        key: str = "",
    ) -> MemoryItem:
        now = now or datetime.now().replace(microsecond=0)
        if key:
            for it in self.items:
                if it.key == key:
                    return it  # idempotent
        item = MemoryItem(text=text, kind=kind, created_at=now.isoformat(), importance=importance, key=key)
        item.vector = self.embedder.embed(text)
        self.items.append(item)
        self._persist(item)
        return item

    def index_lessons(self, ledger: Ledger, now: Optional[datetime] = None) -> int:
        """Put live lessons into the index (idempotent). Returns how many were added."""
        n = 0
        for lesson in ledger.live():
            key = f"lesson:{lesson.id}"
            if any(it.key == key for it in self.items):
                continue
            created = lesson.activated_at or None
            self.add(
                lesson.text, kind="lesson", importance=max(lesson.importance, 0.8),
                now=datetime.fromisoformat(created) if created else now, key=key,
            )
            n += 1
        return n

    def retrieve(
        self,
        query: str,
        *,
        k: int = 5,
        now: Optional[datetime] = None,
        kinds: Optional[Sequence[str]] = None,
        weights: Tuple[float, float, float] = (W_RELEVANCE, W_RECENCY, W_IMPORTANCE),
        half_life_hours: float = HALF_LIFE_HOURS,
        mmr_lambda: float = MMR_LAMBDA,
    ) -> List[Scored]:
        now = now or datetime.now()
        qv = self.embedder.embed(query)
        wr, wc, wi = weights
        scored: List[Scored] = []
        for it in self.items:
            if kinds and it.kind not in kinds:
                continue
            rel = max(0.0, cosine(qv, it.vector))
            rec = recency_score(it.created_at, now, half_life_hours)
            total = wr * rel + wc * rec + wi * it.importance
            scored.append(Scored(it, total, rel, rec))
        scored.sort(key=lambda s: -s.score)
        return self._mmr(scored, k, mmr_lambda)

    @staticmethod
    def _mmr(cands: List[Scored], k: int, lam: float) -> List[Scored]:
        selected: List[Scored] = []
        pool = list(cands)
        while pool and len(selected) < k:
            best, best_val = None, float("-inf")
            for c in pool:
                redundancy = max((cosine(c.item.vector, s.item.vector) for s in selected), default=0.0)
                val = lam * c.score - (1 - lam) * redundancy
                if val > best_val:
                    best, best_val = c, val
            selected.append(best)  # type: ignore[arg-type]
            pool.remove(best)  # type: ignore[arg-type]
        return selected
