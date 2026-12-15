# SPDX-License-Identifier: MIT
"""Regression cases: a rule is only real if a bad draft can still fail it.

Every live lesson with `bad_examples` compiles to a must-block case; every
`good_examples` entry compiles to a must-pass case (guards against rules that
become so broad they block everything). Detectors are code, and code regresses,
so they get tests like any other code.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, List, Optional

from .gate import PreSendGate
from .ledger import Ledger


@dataclass
class RegressionCase:
    name: str
    draft: str
    must_block: bool
    lesson_id: Optional[int] = None


@dataclass
class CaseResult:
    case: RegressionCase
    passed: bool
    detail: str


def cases_from_ledger(ledger: Ledger) -> List[RegressionCase]:
    out: List[RegressionCase] = []
    for lesson in ledger.live():
        for i, bad in enumerate(lesson.bad_examples):
            out.append(RegressionCase(f"L{lesson.id}-bad-{i}", bad, True, lesson.id))
        for i, good in enumerate(lesson.good_examples):
            out.append(RegressionCase(f"L{lesson.id}-good-{i}", good, False, lesson.id))
    return out


def run_regression(gate: PreSendGate, cases: Iterable[RegressionCase]) -> List[CaseResult]:
    results = []
    for c in cases:
        verdict = gate.check(c.draft)
        blocked = not verdict.ok
        ok = blocked == c.must_block
        want = "blocked" if c.must_block else "passed"
        got = "blocked" if blocked else "passed"
        results.append(CaseResult(c, ok, f"expected {want}, got {got}"))
    return results


def summarize(results: List[CaseResult]) -> str:
    ok = sum(1 for r in results if r.passed)
    return f"{ok}/{len(results)} regression cases passed"


def save_cases(path: str | Path, cases: Iterable[RegressionCase]) -> None:
    Path(path).write_text(json.dumps([asdict(c) for c in cases], ensure_ascii=False, indent=2), encoding="utf-8")


def load_cases(path: str | Path) -> List[RegressionCase]:
    return [RegressionCase(**d) for d in json.loads(Path(path).read_text(encoding="utf-8"))]
