# SPDX-License-Identifier: MIT
"""Pre-send gate: block drafts that violate live rules.

Detection layers per lesson (all optional, any hit blocks):
  - patterns: case-insensitive regexes (cheap, precise, brittle)
  - probes:   paraphrase sentences matched by embedding cosine (>= 0.58),
              compared against each sentence of the draft, so rewording
              the same mistake is still caught
Extra project-specific checks can be plugged in as callables.

A blocked draft goes back to the model with the violated rules attached;
the loop in `agent.py` retries a bounded number of times.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .embedding import Embedder, cosine, get_embedder
from .ledger import Ledger, Lesson

SEMANTIC_THRESHOLD = 0.58

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？\n])\s*")


@dataclass
class Violation:
    lesson_id: Optional[int]
    kind: str  # "pattern" | "probe" | "check"
    detail: str
    advice: str = ""


@dataclass
class Verdict:
    ok: bool
    violations: List[Violation] = field(default_factory=list)

    def feedback(self) -> str:
        """Text to hand back to the drafting model."""
        return "\n".join(
            f"- [{v.kind}] {v.detail}" + (f" Instead: {v.advice}" if v.advice else "")
            for v in self.violations
        )


Check = Callable[[str], Optional[Violation]]


class PreSendGate:
    def __init__(
        self,
        ledger: Ledger,
        embedder: Optional[Embedder] = None,
        semantic_threshold: float = SEMANTIC_THRESHOLD,
        extra_checks: Optional[List[Check]] = None,
    ):
        self.ledger = ledger
        self.embedder = embedder or get_embedder()
        self.threshold = semantic_threshold
        self.extra_checks = extra_checks or []
        self._probe_cache: Dict[str, List[float]] = {}

    def _probe_vec(self, probe: str) -> List[float]:
        if probe not in self._probe_cache:
            self._probe_cache[probe] = self.embedder.embed(probe)
        return self._probe_cache[probe]

    def check_lesson(self, draft: str, lesson: Lesson) -> List[Violation]:
        out: List[Violation] = []
        for pat in lesson.patterns:
            m = re.search(pat, draft, re.I)
            if m:
                out.append(Violation(lesson.id, "pattern", f"rule {lesson.id}: avoid '{lesson.wrong}' (matched '{m.group(0)}')", lesson.right))
                break
        if not out and lesson.probes:
            sents = [s.strip() for s in _SENT_SPLIT.split(draft) if s.strip()] or [draft]
            vecs = [self.embedder.embed(s) for s in sents]
            for probe in lesson.probes:
                pv = self._probe_vec(probe)
                best = max(cosine(pv, v) for v in vecs)
                if best >= self.threshold:
                    out.append(Violation(lesson.id, "probe", f"rule {lesson.id}: avoid '{lesson.wrong}' (similar to '{probe}', cos={best:.2f})", lesson.right))
                    break
        return out

    def check(self, draft: str, *, scope: Optional[str] = None) -> Verdict:
        violations: List[Violation] = []
        for lesson in self.ledger.live():
            if scope and lesson.scope and scope not in lesson.scope:
                continue
            violations.extend(self.check_lesson(draft, lesson))
        for fn in self.extra_checks:
            v = fn(draft)
            if v:
                violations.append(v)
        return Verdict(ok=not violations, violations=violations)
