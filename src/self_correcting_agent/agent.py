# SPDX-License-Identifier: MIT
"""A neutral demo agent wiring the pieces into one turn.

    prepare token -> brief (memories + live lessons) -> draft -> gate -> (retry) -> send

The "model" is any callable `draft_fn(user_message, brief, feedback) -> str`;
plug in a real LLM call there. Nothing in this package calls a model itself.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from .capture import Capture, CaptureResult
from .gate import PreSendGate, Verdict
from .ledger import Ledger
from .memory import MemoryStore
from .turn_guard import TurnGuard

DraftFn = Callable[[str, str, str], str]


@dataclass
class TurnResult:
    sent: Optional[str]
    attempts: int
    blocked_drafts: List[str]
    last_verdict: Optional[Verdict]
    error: Optional[str] = None


class DemoAgent:
    def __init__(self, workdir: str | Path, draft_fn: DraftFn, max_attempts: int = 3):
        wd = Path(workdir)
        wd.mkdir(parents=True, exist_ok=True)
        self.dir = wd
        self.ledger = Ledger(wd / "lessons.jsonl")
        self.memory = MemoryStore(wd / "memory.jsonl")
        self.gate = PreSendGate(self.ledger, embedder=self.memory.embedder)
        self.guard = TurnGuard(wd / "turn_token.json")
        self.capture = Capture(self.ledger)
        self.draft_fn = draft_fn
        self.max_attempts = max_attempts
        self.sent_log = wd / "sent.jsonl"

    def brief(self, user_message: str, now: Optional[datetime] = None, k: int = 4) -> str:
        self.memory.index_lessons(self.ledger, now=now)
        hits = self.memory.retrieve(user_message, k=k, now=now)
        return "\n".join(f"[{h.item.kind}] {h.item.text}" for h in hits)

    def respond(self, user_message: str, *, now: Optional[datetime] = None) -> TurnResult:
        now = now or datetime.now()
        token = self.guard.prepare(now=now)
        brief = self.brief(user_message, now)
        feedback, blocked = "", []
        verdict = None
        for attempt in range(1, self.max_attempts + 1):
            draft = self.draft_fn(user_message, brief, feedback)
            verdict = self.gate.check(draft)
            if verdict.ok:
                err = self.guard.verify(token, now=now)
                if err:
                    return TurnResult(None, attempt, blocked, verdict, err)
                self.guard.commit(token, now=now)
                with self.sent_log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": now.isoformat(), "text": draft}, ensure_ascii=False) + "\n")
                self.memory.add(f"user: {user_message} / agent: {draft}", now=now)
                return TurnResult(draft, attempt, blocked, verdict)
            blocked.append(draft)
            feedback = verdict.feedback()
        return TurnResult(None, self.max_attempts, blocked, verdict, "all_drafts_blocked")

    def correct(self, complaint: str, *, wrong: str, right: str, patterns=None, probes=None,
                bad_examples=None, good_examples=None, activate: bool = True,
                now: Optional[datetime] = None) -> CaptureResult:
        """User correction in, rule out. Activating immediately is the demo default;
        production flows can keep it as a draft until the user confirms."""
        res = self.capture.from_complaint(
            complaint, wrong=wrong, right=right, now=now,
            patterns=patterns or [], probes=probes or [],
            bad_examples=bad_examples or [], good_examples=good_examples or [],
        )
        if res.action == "created" and activate and res.lesson:
            res.lesson = self.ledger.activate(res.lesson.id, now=now)
        return res
