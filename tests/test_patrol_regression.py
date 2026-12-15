# SPDX-License-Identifier: MIT
import json
from datetime import date, datetime, timedelta

from self_correcting_agent.gate import PreSendGate
from self_correcting_agent.ledger import Ledger
from self_correcting_agent.patrol import PLACEHOLDER, Patrol, health_score, Finding
from self_correcting_agent.regression import cases_from_ledger, run_regression, save_cases, load_cases, summarize

T0 = datetime(2026, 1, 1, 9, 0)


def setup(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("comfort template", "answer directly", draft=False, now=T0,
            patterns=[r"deep breath"], bad_examples=["Take a deep breath."], good_examples=["Which test fails?"])
    return led, PreSendGate(led)


def test_regression_pass_and_catches_loosened_rule(tmp_path):
    led, gate = setup(tmp_path)
    res = run_regression(gate, cases_from_ledger(led))
    assert len(res) == 2 and all(r.passed for r in res) and summarize(res) == "2/2 regression cases passed"
    led.update(1, patterns=[r"something else entirely"])  # someone weakens the detector
    res = run_regression(gate, cases_from_ledger(led))
    assert [r.passed for r in res] == [False, True]


def test_regression_catches_overbroad_rule(tmp_path):
    led, gate = setup(tmp_path)
    led.update(1, patterns=[r"."])  # blocks everything
    res = run_regression(gate, cases_from_ledger(led))
    assert [r.passed for r in res] == [True, False]


def test_cases_roundtrip(tmp_path):
    led, _ = setup(tmp_path)
    save_cases(tmp_path / "c.json", cases_from_ledger(led))
    assert [c.name for c in load_cases(tmp_path / "c.json")] == ["L1-bad-0", "L1-good-0"]


def test_patrol_finds_violation_and_records_it(tmp_path):
    led, gate = setup(tmp_path)
    sent = [{"ts": (T0 + timedelta(hours=2)).isoformat(), "text": "Take a deep breath."},
            {"ts": (T0 + timedelta(hours=3)).isoformat(), "text": "Which test fails?"}]
    p = Patrol(led, gate)
    rep = p.run(sent, now=T0 + timedelta(days=1))
    assert [f.check for f in rep.by_check("rule_violation")] == ["rule_violation"]
    assert rep.score == 92.0 and rep.confidence == 1.0
    p.run(sent, now=T0 + timedelta(days=1))  # idempotent: same message not double-counted
    assert len(led.get(1).violations) == 1


def test_patrol_no_turns_means_no_score(tmp_path):
    led, gate = setup(tmp_path)
    rep = Patrol(led, gate).run([], now=T0 + timedelta(days=1))
    assert rep.score is None and rep.confidence == 0.0


def test_patrol_complaint_gap_and_hygiene(tmp_path):
    led, gate = setup(tmp_path)
    led.add("x", PLACEHOLDER, now=T0)  # stale draft with placeholder fix
    led.add("no detector", "y", draft=False, now=T0)
    rep = Patrol(led, gate).run([{"ts": T0.isoformat(), "text": "hi"}],
                                ["why do you always repeat the invoice number, stop doing that again"], now=T0 + timedelta(days=5))
    checks = {f.check for f in rep.findings}
    assert {"complaint_gap", "stale_draft", "template_lesson", "live_without_detector"} <= checks


def test_patrol_escalates_ineffective_rule(tmp_path):
    led, gate = setup(tmp_path)
    for d in (1, 8, 9, 10):
        led.record_violation(1, T0 + timedelta(days=d))
    rep = Patrol(led, gate).run([], now=T0 + timedelta(days=10), record=False)
    assert rep.by_check("ineffective_rule")


def test_history_gap_detection(tmp_path):
    led, gate = setup(tmp_path)
    h = tmp_path / "h.jsonl"
    days = [date(2026, 11, d) for d in (3, 4, 5, 20, 21)]
    h.write_text("\n".join(json.dumps({"date": d.isoformat()}) for d in days))
    gaps = Patrol(led, gate, h).history_gaps()
    assert gaps == [(date(2026, 11, 6), date(2026, 11, 19))]


def test_health_score_caps():
    high = lambda n: [Finding("a", "high", "")] * n
    assert health_score(high(5)) == 60.0
    assert health_score(high(20)) == health_score(high(14)) == 0.0  # floor at 0, items beyond the cap ignored
    assert health_score([Finding("a", "medium", "")] * 9) == 85.0  # only 5 medium items counted
    assert health_score([]) == 100.0


def test_pre_activation_messages_are_baseline_not_findings(tmp_path):
    led, gate = setup(tmp_path)
    old = [{"ts": (T0 - timedelta(hours=5)).isoformat(), "text": "Take a deep breath."}]
    rep = Patrol(led, gate).run(old, now=T0 + timedelta(days=1))
    assert not rep.by_check("rule_violation")
    assert led.effectiveness(1, now=T0 + timedelta(days=1))["before"] == 1
