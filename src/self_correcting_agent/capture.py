# SPDX-License-Identifier: MIT
"""Correction capture: complaint -> existing lesson, or a new draft.

Paths that feed the ledger (all of them go through `Capture` or the same `Ledger.add`):
  1. direct complaint        -> Capture.from_complaint
  2. periodic review of logs -> Capture.from_review_findings
  3. batch mining of history -> Capture.mine
  4. low judge score         -> Capture.from_low_score (threshold 0.62)
  5. patrol gap check        -> Patrol.complaint_gap (re-uses Capture)

Dedupe uses character-bigram Dice similarity >= 0.45 against existing lessons
that are not retired/merged. A repeat complaint bumps the old lesson's counter
instead of creating a near-duplicate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional

from .embedding import dice
from .ledger import Ledger, Lesson

SIMILARITY_THRESHOLD = 0.45
LOW_SCORE_THRESHOLD = 0.62

# Generic complaint shapes, English and Chinese. Deliberately conservative.
COMPLAINT_PATTERNS = [
    r"\b(stop|quit|don'?t)\b.{0,40}\b(saying|replying|answering|doing|using|starting)\b",
    r"\b(i (already )?(told|said|asked)) you\b",
    r"\bnot what i (asked|wanted|meant)\b",
    r"\b(that'?s|this is) (wrong|not right|not true)\b",
    r"\bagain\?+",
    r"(别再|不要再|不要总是|别总是|说过多少次|又来了|你怎么又)",
    r"(不是我要的|不对|搞错了|答非所问)",
]
_COMPLAINT_RE = [re.compile(p, re.I) for p in COMPLAINT_PATTERNS]


def looks_like_complaint(text: str) -> bool:
    return any(r.search(text) for r in _COMPLAINT_RE)


@dataclass
class CaptureResult:
    action: str  # "created" | "duplicate" | "ignored"
    lesson: Optional[Lesson] = None
    similarity: float = 0.0


class Capture:
    def __init__(self, ledger: Ledger, threshold: float = SIMILARITY_THRESHOLD):
        self.ledger = ledger
        self.threshold = threshold

    def find_similar(self, text: str) -> tuple[Optional[Lesson], float]:
        best, best_s = None, 0.0
        for lesson in self.ledger.all():
            if lesson.status in ("retired", "merged"):
                continue
            s = max(dice(text, lesson.text), dice(text, lesson.wrong))
            if s > best_s:
                best, best_s = lesson, s
        return best, best_s

    def from_complaint(
        self,
        complaint: str,
        *,
        wrong: str,
        right: str,
        source: str = "",
        now: Optional[datetime] = None,
        **kw,
    ) -> CaptureResult:
        """The user said something is wrong. `wrong`/`right` describe it."""
        probe = wrong + " -> " + right
        existing, sim = self.find_similar(probe)
        if existing is not None and sim >= self.threshold:
            self.ledger.touch(existing.id)
            return CaptureResult("duplicate", self.ledger.get(existing.id), sim)
        lesson = self.ledger.add(
            wrong, right, draft=True, source=source or complaint[:200], now=now, **kw
        )
        return CaptureResult("created", lesson, sim)

    def from_low_score(
        self,
        turn_score: float,
        *,
        wrong: str,
        right: str,
        source: str = "",
        now: Optional[datetime] = None,
    ) -> CaptureResult:
        if turn_score >= LOW_SCORE_THRESHOLD:
            return CaptureResult("ignored")
        return self.from_complaint(
            f"judge score {turn_score:.2f}", wrong=wrong, right=right,
            source=source or f"judge:{turn_score:.2f}", now=now, trigger="low_score",
        )

    def from_review_findings(self, findings: Iterable[dict], now: Optional[datetime] = None) -> List[CaptureResult]:
        """Nightly review: each finding is {"wrong":..., "right":..., "source":...}."""
        return [
            self.from_complaint(f.get("source", "review"), wrong=f["wrong"], right=f["right"],
                                source=f.get("source", "review"), now=now, trigger="nightly_review")
            for f in findings
        ]

    def mine(self, messages: Iterable[str], now: Optional[datetime] = None) -> List[CaptureResult]:
        """Batch mining: scan old user messages for complaint-shaped lines.

        Mined lessons have no good `right` yet, so they are flagged as templates
        that a human (or a reviewer model) must turn into concrete advice; see
        `Patrol.template_lessons`.
        """
        seen: set = set()
        results = []
        for msg in messages:
            norm = re.sub(r"\s+", " ", msg.strip().lower())
            if norm in seen or not looks_like_complaint(msg):
                continue
            seen.add(norm)
            results.append(
                self.from_complaint(
                    msg, wrong=msg.strip(), right="(needs a concrete replacement behaviour)",
                    source="mined", now=now, trigger="mined",
                )
            )
        return results
