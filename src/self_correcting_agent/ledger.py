# SPDX-License-Identifier: MIT
"""Append-only lesson ledger.

A lesson is one user correction turned into a rule:
  wrong -> what the agent did, right -> what it should do instead.

Storage is JSON Lines. Every state change appends a full snapshot of the
lesson; the latest snapshot per id wins, older ones stay as history. Nothing
is ever deleted, so any rule can be audited or restored.

State machine
-------------
    draft --activate--> live --retire--> retired
      |                  |
      |                  +--merge----> merged (points at the lesson it was folded into)
      +--shelve (manual, or automatic after 14 days)--> shelved --unshelve--> draft
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional

STATUSES = ("draft", "live", "shelved", "retired", "merged")
DRAFT_TTL_DAYS = 14
WEEKLY_REVIEW_SIZE = 3


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


@dataclass
class Lesson:
    id: int
    wrong: str
    right: str
    date: str = ""
    trigger: str = "normal_chat"
    scope: List[str] = field(default_factory=lambda: ["normal_chat"])
    source: str = ""  # where the correction came from (a message id, a log line...)
    status: str = "draft"
    encoded: bool = False  # already enforced by some mechanism outside the ledger?
    encoded_in: str = ""
    # Detectors: what the gate and patrol look for.
    patterns: List[str] = field(default_factory=list)  # regexes (case-insensitive)
    probes: List[str] = field(default_factory=list)  # paraphrases for semantic matching
    bad_examples: List[str] = field(default_factory=list)  # drafts that MUST be blocked
    good_examples: List[str] = field(default_factory=list)  # drafts that MUST pass
    # Lifecycle bookkeeping.
    created_at: str = ""
    activated_at: str = ""
    shelved_reason: str = ""
    merged_into: Optional[int] = None
    complaints: int = 1  # how many times the user raised it
    violations: List[str] = field(default_factory=list)  # timestamps of detected repeats
    importance: float = 0.5

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, d: dict) -> "Lesson":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})

    @property
    def text(self) -> str:
        """The text used for similarity and retrieval."""
        return (self.wrong + " -> " + self.right).strip()

    @property
    def has_detector(self) -> bool:
        return bool(self.patterns or self.probes)


class LedgerError(Exception):
    pass


class Ledger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()

    # ---- storage -------------------------------------------------------
    def _snapshots(self) -> Iterable[Lesson]:
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield Lesson.from_dict(json.loads(line))

    def _latest(self) -> Dict[int, Lesson]:
        out: Dict[int, Lesson] = {}
        for lesson in self._snapshots():
            out[lesson.id] = lesson
        return out

    def _append(self, lesson: Lesson) -> Lesson:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(lesson.to_json() + "\n")
        return lesson

    def history(self, lesson_id: int) -> List[Lesson]:
        return [x for x in self._snapshots() if x.id == lesson_id]

    # ---- reads ---------------------------------------------------------
    def all(self) -> List[Lesson]:
        return sorted(self._latest().values(), key=lambda x: x.id)

    def get(self, lesson_id: int) -> Lesson:
        try:
            return self._latest()[lesson_id]
        except KeyError:
            raise LedgerError(f"no lesson with id {lesson_id}") from None

    def by_status(self, status: str) -> List[Lesson]:
        if status not in STATUSES:
            raise LedgerError(f"unknown status {status!r}")
        return [x for x in self.all() if x.status == status]

    def live(self) -> List[Lesson]:
        return self.by_status("live")

    def counts(self) -> Dict[str, int]:
        c = {s: 0 for s in STATUSES}
        for x in self.all():
            c[x.status] = c.get(x.status, 0) + 1
        return c

    # ---- writes --------------------------------------------------------
    def add(
        self,
        wrong: str,
        right: str,
        *,
        draft: bool = True,
        now: Optional[datetime] = None,
        **kw,
    ) -> Lesson:
        now = now or _now()
        ids = [x.id for x in self._snapshots()]
        lesson = Lesson(
            id=(max(ids) + 1) if ids else 1,
            wrong=wrong.strip(),
            right=right.strip(),
            date=now.date().isoformat(),
            created_at=_iso(now),
            status="draft",
            **kw,
        )
        self._append(lesson)
        if not draft:
            return self.activate(lesson.id, now=now)
        return lesson

    def _transition(self, lesson_id: int, status: str, now: datetime, **changes) -> Lesson:
        lesson = self.get(lesson_id)
        lesson.status = status
        for k, v in changes.items():
            setattr(lesson, k, v)
        return self._append(lesson)

    def activate(self, lesson_id: int, *, now: Optional[datetime] = None) -> Lesson:
        """draft/shelved -> live. Starts the effectiveness clock."""
        now = now or _now()
        lesson = self.get(lesson_id)
        if lesson.status in ("retired", "merged"):
            raise LedgerError(f"lesson {lesson_id} is {lesson.status}; add a new lesson instead")
        return self._transition(lesson_id, "live", now, activated_at=_iso(now), shelved_reason="")

    def shelve(self, lesson_id: int, reason: str = "manual", *, now: Optional[datetime] = None) -> Lesson:
        return self._transition(lesson_id, "shelved", now or _now(), shelved_reason=reason)

    def unshelve(self, lesson_id: int, *, now: Optional[datetime] = None) -> Lesson:
        lesson = self.get(lesson_id)
        if lesson.status != "shelved":
            raise LedgerError(f"lesson {lesson_id} is not shelved")
        # Back to draft with a fresh clock, so it does not get shelved again at once.
        return self._transition(lesson_id, "draft", now or _now(), created_at=_iso(now or _now()), shelved_reason="")

    def retire(self, lesson_id: int, reason: str = "retired", *, now: Optional[datetime] = None) -> Lesson:
        return self._transition(lesson_id, "retired", now or _now(), shelved_reason=reason)

    def merge(self, lesson_id: int, into: int, *, now: Optional[datetime] = None) -> Lesson:
        if lesson_id == into:
            raise LedgerError("cannot merge a lesson into itself")
        target = self.get(into)
        if target.status in ("retired", "merged"):
            raise LedgerError(f"merge target {into} is {target.status}")
        src = self.get(lesson_id)
        target.complaints += src.complaints
        self._append(target)
        return self._transition(lesson_id, "merged", now or _now(), merged_into=into)

    def touch(self, lesson_id: int) -> Lesson:
        """The user raised the same complaint again."""
        lesson = self.get(lesson_id)
        lesson.complaints += 1
        return self._append(lesson)

    def update(self, lesson_id: int, **changes) -> Lesson:
        lesson = self.get(lesson_id)
        for k, v in changes.items():
            if not hasattr(lesson, k) or k in ("id", "status"):
                raise LedgerError(f"cannot update field {k!r}")
            setattr(lesson, k, v)
        return self._append(lesson)

    def record_violation(self, lesson_id: int, when: Optional[datetime] = None) -> Lesson:
        lesson = self.get(lesson_id)
        lesson.violations.append(_iso(when or _now()))
        return self._append(lesson)

    # ---- keeping the ledger from bloating -------------------------------
    def auto_shelve(self, *, now: Optional[datetime] = None, ttl_days: int = DRAFT_TTL_DAYS) -> List[Lesson]:
        """Drafts nobody confirmed within ttl_days are shelved (never deleted)."""
        now = now or _now()
        out = []
        for lesson in self.by_status("draft"):
            created = datetime.fromisoformat(lesson.created_at) if lesson.created_at else now
            if now - created > timedelta(days=ttl_days):
                out.append(self.shelve(lesson.id, f"auto-shelved: unconfirmed for {ttl_days} days", now=now))
        return out

    def weekly_review(self, n: int = WEEKLY_REVIEW_SIZE) -> List[Lesson]:
        """Surface at most n pending drafts (oldest first, most-complained first)."""
        drafts = sorted(self.by_status("draft"), key=lambda x: (-x.complaints, x.created_at))
        return drafts[:n]

    # ---- effectiveness --------------------------------------------------
    def effectiveness(
        self,
        lesson_id: int,
        *,
        now: Optional[datetime] = None,
        window_days: int = 7,
    ) -> dict:
        """Violation counts per window since the lesson went live.

        A rule is ineffective if violations keep rising after it took effect:
        with at least two windows of data, the latest window has strictly more
        violations than the one before it. Ineffective rules should be escalated
        (fix the mechanism, not the prompt) rather than rewritten again.
        """
        now = now or _now()
        lesson = self.get(lesson_id)
        if lesson.status != "live" or not lesson.activated_at:
            return {"id": lesson_id, "windows": [], "before": 0, "ineffective": False, "reason": "not live"}
        start = datetime.fromisoformat(lesson.activated_at)
        n_windows = max(1, int((now - start).days // window_days) + 1)
        windows = [0] * n_windows
        before = 0
        for ts in lesson.violations:
            t = datetime.fromisoformat(ts)
            if t < start:
                before += 1
                continue
            idx = min(int((t - start).days // window_days), n_windows - 1)
            windows[idx] += 1
        ineffective = len(windows) >= 2 and windows[-1] > windows[-2]
        reason = "violations rising after activation" if ineffective else "ok"
        return {"id": lesson_id, "windows": windows, "before": before, "ineffective": ineffective, "reason": reason}
