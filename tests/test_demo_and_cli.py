# SPDX-License-Identifier: MIT
import json
import runpy
from datetime import datetime, timedelta
from pathlib import Path

from self_correcting_agent.agent import DemoAgent
from self_correcting_agent.cli import main

T0 = datetime(2026, 1, 5, 9, 0)
ROOT = Path(__file__).resolve().parents[1]


def model(user, brief, feedback):
    if feedback:
        return f"About '{user}': which step fails?"
    return "Take a deep breath, you are safe. Anyway."


def test_correction_becomes_rule_and_blocks_next_draft(tmp_path):
    agent = DemoAgent(tmp_path, model)
    first = agent.respond("build fails", now=T0)
    assert "deep breath" in first.sent  # no rule yet: the habit goes out
    res = agent.correct("stop with the comfort templates", wrong="generic comfort template opening",
                        right="answer the specific thing", patterns=[r"deep breath"],
                        bad_examples=["Take a deep breath."], now=T0 + timedelta(minutes=1))
    assert res.action == "created" and res.lesson.status == "live"
    second = agent.respond("tests fail too", now=T0 + timedelta(minutes=2))
    assert second.attempts == 2 and len(second.blocked_drafts) == 1
    assert "deep breath" not in second.sent


def test_repeat_complaint_does_not_create_second_rule(tmp_path):
    agent = DemoAgent(tmp_path, model)
    agent.correct("c", wrong="generic comfort template opening", right="answer directly", patterns=["x"], now=T0)
    res = agent.correct("c again", wrong="generic comfort template opening", right="answer directly", now=T0)
    assert res.action == "duplicate" and len(agent.ledger.all()) == 1


def test_all_blocked_is_reported_not_sent(tmp_path):
    agent = DemoAgent(tmp_path, lambda u, b, f: "Take a deep breath.", max_attempts=2)
    agent.correct("c", wrong="comfort template", right="answer", patterns=["deep breath"], now=T0)
    r = agent.respond("hi", now=T0)
    assert r.sent is None and r.error == "all_drafts_blocked" and r.attempts == 2
    assert not agent.sent_log.exists()


def test_cli_flow(tmp_path, capsys):
    d = str(tmp_path / "w")
    assert main(["--dir", d, "add", "--wrong", "comfort template", "--right", "answer", "--pattern", "deep breath",
                 "--bad", "Take a deep breath.", "--activate"]) == 0
    assert main(["--dir", d, "gate", "Take a deep breath."]) == 1
    assert main(["--dir", d, "gate", "Which test fails?"]) == 0
    assert main(["--dir", d, "regress"]) == 0
    assert main(["--dir", d, "add", "--wrong", "a", "--right", "b", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "BLOCKED" in out and "1/1 regression cases passed" in out and '"wrong": "a"' in out
    assert main(["--dir", d, "list"]) == 0
    assert main(["--dir", d, "maintain"]) == 0


def test_example_script_runs(capsys):
    runpy.run_path(str(ROOT / "examples" / "soothing_template_demo.py"), run_name="__main__")
    out = capsys.readouterr().out
    assert "blocked drafts:" in out and "2/2 regression cases passed" in out
