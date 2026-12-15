# SPDX-License-Identifier: MIT
from datetime import datetime

from self_correcting_agent.gate import PreSendGate, Violation
from self_correcting_agent.ledger import Ledger
from self_correcting_agent.turn_guard import TurnGuard
from datetime import timedelta

T0 = datetime(2026, 1, 1)


def make(tmp_path, **kw):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("generic comfort template", "answer the specific thing", draft=False, now=T0,
            patterns=[r"deep breath", r"you('re| are) safe"],
            probes=["Don't worry, everything is going to be fine, just relax."], **kw)
    return led, PreSendGate(led)


def test_pattern_blocks(tmp_path):
    led, gate = make(tmp_path)
    v = gate.check("Take a deep breath. Now, your question.")
    assert not v.ok and v.violations[0].kind == "pattern" and v.violations[0].lesson_id == 1
    assert "answer the specific thing" in v.feedback()


def test_clean_draft_passes(tmp_path):
    _, gate = make(tmp_path)
    assert gate.check("Which test fails first? Paste the error.").ok


def test_semantic_probe_catches_rewording(tmp_path):
    _, gate = make(tmp_path)
    v = gate.check("Here is the answer. Don't worry, everything is going to be fine, relax a little.")
    assert not v.ok and v.violations[0].kind == "probe"


def test_only_live_rules_enforced(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("x", "y", draft=True, now=T0, patterns=["forbidden"])
    gate = PreSendGate(led)
    assert gate.check("this is forbidden").ok  # draft rules do not block yet
    led.activate(1, now=T0)
    assert not gate.check("this is forbidden").ok
    led.shelve(1, now=T0)
    assert gate.check("this is forbidden").ok


def test_scope_filter(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("x", "y", draft=False, now=T0, patterns=["lol"], scope=["casual"])
    gate = PreSendGate(led)
    assert gate.check("lol", scope="formal").ok
    assert not gate.check("lol", scope="casual").ok


def test_extra_checks(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    gate = PreSendGate(led, extra_checks=[lambda d: Violation(None, "check", "leaks internal id") if "ENGINE-" in d else None])
    assert not gate.check("see ENGINE-42").ok and gate.check("fine").ok


def test_turn_token_single_use(tmp_path):
    g = TurnGuard(tmp_path / "t.json")
    now = datetime(2026, 1, 1, 12, 0)
    assert g.verify(None, now=now) == "no_turn_token"
    tok = g.prepare(now=now)
    assert g.verify(tok, now=now) is None
    g.commit(tok, now=now)
    assert g.verify(tok, now=now) == "reused_turn_token"


def test_turn_token_goes_stale(tmp_path):
    g = TurnGuard(tmp_path / "t.json")
    now = datetime(2026, 1, 1, 12, 0)
    tok = g.prepare(now=now)
    assert g.verify(tok, now=now + timedelta(minutes=21)) == "stale_turn_token"
    tok2 = g.prepare(now=now)
    assert g.verify(tok, now=now) == "stale_turn_token"  # superseded
    assert g.verify(tok2, now=now) is None
