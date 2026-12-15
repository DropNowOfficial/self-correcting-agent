# SPDX-License-Identifier: MIT
"""End-to-end demo with a fake model. No network, no downloads.

Story: the agent opens replies with a generic comfort template. The user says
to stop. That one correction becomes a rule; the next draft with the same
mistake is blocked and rewritten before it is ever sent.

Run:  python examples/soothing_template_demo.py
"""
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from self_correcting_agent.agent import DemoAgent  # noqa: E402
from self_correcting_agent.patrol import Patrol  # noqa: E402
from self_correcting_agent.regression import cases_from_ledger, run_regression, summarize  # noqa: E402


def fake_model(user_message: str, brief: str, feedback: str) -> str:
    """Stands in for an LLM. Habit: start with a comfort template.
    It only stops when the gate's feedback is passed back to it."""
    if feedback:
        return f"You mentioned: '{user_message}'. Which part is blocking you most, the setup or the tests?"
    return "Take a deep breath, you are safe, everything will be okay. " + "Anyway, about your question."


def main() -> None:
    t0 = datetime(2026, 1, 5, 9, 0)
    with tempfile.TemporaryDirectory() as td:
        agent = DemoAgent(td, fake_model)

        print("--- turn 1 (no rules yet) ---")
        r = agent.respond("my build keeps failing", now=t0)
        print("sent:", r.sent)

        print("\n--- user corrects the agent ---")
        res = agent.correct(
            "stop replying with generic comfort templates",
            wrong="opens with a generic comfort template instead of answering",
            right="respond to the specific thing the user just said; no stock reassurance",
            patterns=[r"deep breath", r"you('re| are) safe", r"everything will be (okay|fine|alright)"],
            probes=["Don't worry, everything is going to be fine, just relax."],
            bad_examples=["Take a deep breath, you are safe."],
            good_examples=["Which test fails first? Paste the error and I'll look."],
            now=t0 + timedelta(minutes=5),
        )
        print(res.action, "-> lesson", res.lesson.id, res.lesson.status)

        print("\n--- turn 2 (the same habit, now blocked and rewritten) ---")
        r = agent.respond("now the tests fail too", now=t0 + timedelta(minutes=10))
        print("blocked drafts:", r.blocked_drafts)
        print("sent:", r.sent, f"(attempts={r.attempts})")

        print("\n--- regression + patrol ---")
        print(summarize(run_regression(agent.gate, cases_from_ledger(agent.ledger))))
        sent = [__import__("json").loads(x) for x in agent.sent_log.read_text().splitlines()]
        rep = Patrol(agent.ledger, agent.gate).run(sent, now=t0 + timedelta(days=1), record=False)
        print("health:", rep.score, "findings:", [f.check for f in rep.findings])


if __name__ == "__main__":
    main()
