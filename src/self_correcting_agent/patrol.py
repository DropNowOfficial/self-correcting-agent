# SPDX-License-Identifier: MIT
"""Patrol: a periodic, independent scan of what the agent actually sent.

The gate stops known mistakes before sending. The patrol assumes the gate may
itself be wrong, or may have been skipped, and re-reads the logs afterwards.

Checks (each yields findings with a severity):
  rule_violation        high    a sent message matches a live rule
  ineffective_rule      high    violations keep rising after the rule went live
  complaint_gap         medium  a user complaint with no matching lesson
  stale_draft           medium  draft unconfirmed for > 3 days
  live_without_detector low     live rule nothing can enforce
  template_lesson       low     lesson whose "right" is still a placeholder

Health score (sketch of the formula used in production):
  100 - 8/high (max 14 counted) - 3/medium (max 5 counted) - 0.5/low (max 10 counted)
If no judgeable turn exists that day, confidence is 0 and score is None, so an
ops-only day cannot masquerade as conversation quality.

Patrol runs must themselves be monitored: `history_gaps` reports days with no
report at all (the production system had a 15-day hole, see docs/lessons.md).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .capture import Capture, looks_like_complaint
from .gate import PreSendGate
from .ledger import Ledger

PLACEHOLDER = "(needs a concrete replacement behaviour)"
STALE_DRAFT_DAYS = 3


@dataclass
class Finding:
    check: str
    severity: str  # high | medium | low
    message: str
    lesson_id: Optional[int] = None


@dataclass
class PatrolReport:
    date: str
    findings: List[Finding] = field(default_factory=list)
    score: Optional[float] = None
    confidence: float = 0.0
    turns_judged: int = 0

    def by_check(self, name: str) -> List[Finding]:
        return [f for f in self.findings if f.check == name]

    def to_json(self) -> str:
        d = {
            "date": self.date, "score": self.score, "confidence": self.confidence,
            "turns_judged": self.turns_judged,
            "findings": [f.__dict__ for f in self.findings],
        }
        return json.dumps(d, ensure_ascii=False)


def health_score(findings: List[Finding]) -> float:
    n = lambda sev: sum(1 for f in findings if f.severity == sev)
    score = 100.0 - 8 * min(n("high"), 14) - 3 * min(n("medium"), 5) - 0.5 * min(n("low"), 10)
    return max(0.0, score)


class Patrol:
    def __init__(self, ledger: Ledger, gate: PreSendGate, history_path: str | Path | None = None):
        self.ledger = ledger
        self.gate = gate
        self.history_path = Path(history_path) if history_path else None

    def run(
        self,
        sent: Iterable[dict],
        user_messages: Iterable[str] = (),
        *,
        now: Optional[datetime] = None,
        record: bool = True,
    ) -> PatrolReport:
        """`sent`: dicts with `ts` (ISO) and `text`. Records new violations in the ledger."""
        now = now or datetime.now()
        sent = list(sent)
        report = PatrolReport(date=now.date().isoformat(), turns_judged=len(sent))
        f = report.findings

        # 1. sent messages vs live rules (the gate re-run after the fact)
        for lesson in self.ledger.live():
            if not lesson.has_detector:
                continue
            for msg in sent:
                if self.gate.check_lesson(msg["text"], lesson):
                    if record and msg["ts"] not in self.ledger.get(lesson.id).violations:
                        self.ledger.record_violation(lesson.id, datetime.fromisoformat(msg["ts"]))
                    # Messages sent before the rule went live only feed the "before"
                    # baseline; they are not failures of the rule.
                    if lesson.activated_at and msg["ts"] < lesson.activated_at:
                        continue
                    f.append(Finding("rule_violation", "high", f"sent message at {msg['ts']} violates rule {lesson.id}", lesson.id))

        # 2. effectiveness
        for lesson in self.ledger.live():
            eff = self.ledger.effectiveness(lesson.id, now=now)
            if eff["ineffective"]:
                f.append(Finding("ineffective_rule", "high",
                                 f"rule {lesson.id} ineffective: windows={eff['windows']}. Escalate to a mechanism fix.", lesson.id))

        # 3. complaint gap: every complaint must map to a lesson
        cap = Capture(self.ledger)
        for msg in user_messages:
            if looks_like_complaint(msg):
                match, sim = cap.find_similar(msg)
                if match is None or sim < 0.25:
                    f.append(Finding("complaint_gap", "medium", f"complaint without a lesson: {msg[:80]!r}"))

        # 4. stale drafts
        for d in self.ledger.by_status("draft"):
            created = datetime.fromisoformat(d.created_at) if d.created_at else now
            if now - created > timedelta(days=STALE_DRAFT_DAYS):
                f.append(Finding("stale_draft", "medium", f"draft {d.id} unconfirmed for >{STALE_DRAFT_DAYS} days", d.id))

        # 5. hygiene
        for lesson in self.ledger.live():
            if not lesson.has_detector:
                f.append(Finding("live_without_detector", "low", f"rule {lesson.id} is live but nothing can enforce it", lesson.id))
        for lesson in self.ledger.all():
            if lesson.status in ("draft", "live") and lesson.right.strip() == PLACEHOLDER:
                f.append(Finding("template_lesson", "low", f"lesson {lesson.id} still has a placeholder fix", lesson.id))

        if report.turns_judged:
            report.confidence = 1.0
            report.score = health_score(f)
        if record and self.history_path:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            with self.history_path.open("a", encoding="utf-8") as fh:
                fh.write(report.to_json() + "\n")
        return report

    def history_dates(self) -> List[date]:
        if not self.history_path or not self.history_path.exists():
            return []
        return sorted({date.fromisoformat(json.loads(l)["date"]) for l in self.history_path.read_text(encoding="utf-8").splitlines() if l.strip()})

    def history_gaps(self, *, until: Optional[date] = None, max_gap_days: int = 2) -> List[Tuple[date, date]]:
        """Stretches with no patrol report at all. The patrol needs a patrol."""
        dates = self.history_dates()
        if not dates:
            return []
        if until:
            dates = dates + [until]
        gaps = []
        for a, b in zip(dates, dates[1:]):
            if (b - a).days > max_gap_days:
                gaps.append((a + timedelta(days=1), b - timedelta(days=1)))
        return gaps
