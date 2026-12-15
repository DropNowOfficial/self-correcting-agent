# SPDX-License-Identifier: MIT
from datetime import datetime

from self_correcting_agent.capture import Capture, looks_like_complaint
from self_correcting_agent.ledger import Ledger

T0 = datetime(2026, 1, 1)


def test_new_complaint_creates_draft(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    res = Capture(led).from_complaint("stop", wrong="opens with a generic comfort template", right="answer directly", now=T0)
    assert res.action == "created" and res.lesson.status == "draft"


def test_similar_complaint_dedupes_and_counts(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    cap = Capture(led)
    cap.from_complaint("x", wrong="opens with a generic comfort template", right="answer directly", now=T0)
    res = cap.from_complaint("x", wrong="starts with a generic comfort template", right="answer directly", now=T0)
    assert res.action == "duplicate" and res.similarity >= 0.45
    assert len(led.all()) == 1 and led.get(1).complaints == 2


def test_different_complaint_is_not_deduped(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    cap = Capture(led)
    cap.from_complaint("x", wrong="opens with a generic comfort template", right="answer directly", now=T0)
    res = cap.from_complaint("x", wrong="sends the same message twice in a row", right="one reply per turn", now=T0)
    assert res.action == "created" and len(led.all()) == 2


def test_low_score_threshold(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    cap = Capture(led)
    assert cap.from_low_score(0.70, wrong="w", right="r").action == "ignored"
    assert cap.from_low_score(0.50, wrong="vague filler answer", right="be specific", now=T0).action == "created"
    assert led.get(1).trigger == "low_score"


def test_mine_finds_complaints_and_dedupes(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    msgs = ["thanks!", "Stop saying that again", "stop saying that again", "别再用这种模板了", "ok cool"]
    res = Capture(led).mine(msgs, now=T0)
    assert len(res) == 2  # one English (deduped), one Chinese
    assert all(r.lesson.right.startswith("(needs") for r in res)


def test_looks_like_complaint():
    assert looks_like_complaint("I already told you not to do that")
    assert looks_like_complaint("你怎么又这样")
    assert not looks_like_complaint("what time is it?")
