# SPDX-License-Identifier: MIT
from datetime import datetime, timedelta

import pytest

from self_correcting_agent.ledger import Ledger, LedgerError

T0 = datetime(2026, 1, 1, 12, 0)


def test_add_is_draft_and_append_only(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    a = led.add("bad thing", "good thing", now=T0)
    assert a.status == "draft" and a.id == 1
    led.activate(a.id, now=T0)
    assert led.get(1).status == "live"
    # history keeps every snapshot, nothing is overwritten
    assert [h.status for h in led.history(1)] == ["draft", "live"]
    assert (tmp_path / "l.jsonl").read_text().count("\n") == 2


def test_ids_increment_and_counts(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("a", "b", now=T0)
    led.add("c", "d", draft=False, now=T0)
    assert led.counts()["draft"] == 1 and led.counts()["live"] == 1
    assert [x.id for x in led.all()] == [1, 2]


def test_shelve_unshelve_retire_merge(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("a", "b", now=T0)
    led.add("a2", "b2", now=T0)
    led.shelve(1, "later", now=T0)
    assert led.get(1).status == "shelved"
    led.unshelve(1, now=T0)
    assert led.get(1).status == "draft"
    led.merge(2, 1, now=T0)
    assert led.get(2).status == "merged" and led.get(2).merged_into == 1
    assert led.get(1).complaints == 2
    led.retire(1, "obsolete", now=T0)
    with pytest.raises(LedgerError):
        led.activate(1)
    with pytest.raises(LedgerError):
        led.merge(1, 1)


def test_auto_shelve_after_14_days(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("old", "x", now=T0)
    led.add("fresh", "y", now=T0 + timedelta(days=13))
    shelved = led.auto_shelve(now=T0 + timedelta(days=15))
    assert [x.id for x in shelved] == [1]
    assert led.get(1).status == "shelved" and "14 days" in led.get(1).shelved_reason
    assert led.get(2).status == "draft"


def test_weekly_review_limits_to_three(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    for i in range(6):
        led.add(f"w{i}", f"r{i}", now=T0 + timedelta(minutes=i))
    led.touch(5)
    review = led.weekly_review()
    assert len(review) == 3 and review[0].id == 5  # most-complained first


def test_effectiveness_flags_rising_violations(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("x", "y", draft=False, now=T0)
    led.record_violation(1, T0 - timedelta(days=1))  # before: not counted as a window
    led.record_violation(1, T0 + timedelta(days=1))  # window 0
    for d in (8, 9, 10):  # window 1: three more -> rising
        led.record_violation(1, T0 + timedelta(days=d))
    eff = led.effectiveness(1, now=T0 + timedelta(days=10))
    assert eff["windows"] == [1, 3] and eff["before"] == 1
    assert eff["ineffective"] is True


def test_effectiveness_ok_when_falling(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("x", "y", draft=False, now=T0)
    for d in (1, 2, 3):
        led.record_violation(1, T0 + timedelta(days=d))
    led.record_violation(1, T0 + timedelta(days=9))
    eff = led.effectiveness(1, now=T0 + timedelta(days=10))
    assert eff["windows"] == [3, 1] and not eff["ineffective"]


def test_effectiveness_needs_two_windows(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("x", "y", draft=False, now=T0)
    led.record_violation(1, T0 + timedelta(days=1))
    assert not led.effectiveness(1, now=T0 + timedelta(days=2))["ineffective"]
