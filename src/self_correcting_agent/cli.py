# SPDX-License-Identifier: MIT
"""Tiny CLI: `sca --dir .sca <command>`

  add --wrong ... --right ... [--pattern RE ...] [--activate]
  list [--status live]
  activate ID | shelve ID | retire ID
  gate "draft text"            exit code 1 if blocked
  regress                      run regression cases compiled from live lessons
  patrol --sent sent.jsonl     scan a sent-message log
  maintain                     auto-shelve stale drafts, show weekly review
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .gate import PreSendGate
from .ledger import Ledger
from .patrol import Patrol
from .regression import cases_from_ledger, run_regression, summarize


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sca")
    ap.add_argument("--dir", default=".sca")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add")
    a.add_argument("--wrong", required=True)
    a.add_argument("--right", required=True)
    a.add_argument("--pattern", action="append", default=[])
    a.add_argument("--probe", action="append", default=[])
    a.add_argument("--bad", action="append", default=[])
    a.add_argument("--good", action="append", default=[])
    a.add_argument("--activate", action="store_true")
    a.add_argument("--dry-run", action="store_true", help="print the ledger row, write nothing")

    l = sub.add_parser("list")
    l.add_argument("--status")
    for name in ("activate", "shelve", "retire"):
        s = sub.add_parser(name)
        s.add_argument("id", type=int)
    g = sub.add_parser("gate")
    g.add_argument("draft")
    sub.add_parser("regress")
    p = sub.add_parser("patrol")
    p.add_argument("--sent", required=True)
    sub.add_parser("maintain")

    args = ap.parse_args(argv)
    d = Path(args.dir)
    ledger = Ledger(d / "lessons.jsonl") if not (args.cmd == "add" and args.dry_run) else None

    if args.cmd == "add":
        kw = dict(patterns=args.pattern, probes=args.probe, bad_examples=args.bad, good_examples=args.good)
        if args.dry_run:
            from .ledger import Lesson
            print(Lesson(id=0, wrong=args.wrong, right=args.right, **kw).to_json())
            return 0
        lesson = ledger.add(args.wrong, args.right, draft=not args.activate, **kw)
        print(f"lesson {lesson.id} -> {lesson.status}")
    elif args.cmd == "list":
        rows = ledger.by_status(args.status) if args.status else ledger.all()
        for x in rows:
            print(f"{x.id:>3} [{x.status:<7}] {x.wrong}  =>  {x.right}")
        print(json.dumps(ledger.counts()))
    elif args.cmd in ("activate", "shelve", "retire"):
        print(getattr(ledger, args.cmd)(args.id).status)
    elif args.cmd == "gate":
        v = PreSendGate(ledger).check(args.draft)
        print("OK" if v.ok else "BLOCKED\n" + v.feedback())
        return 0 if v.ok else 1
    elif args.cmd == "regress":
        res = run_regression(PreSendGate(ledger), cases_from_ledger(ledger))
        for r in res:
            if not r.passed:
                print("FAIL", r.case.name, r.detail)
        print(summarize(res))
        return 0 if all(r.passed for r in res) else 1
    elif args.cmd == "patrol":
        sent = [json.loads(x) for x in Path(args.sent).read_text(encoding="utf-8").splitlines() if x.strip()]
        rep = Patrol(ledger, PreSendGate(ledger), d / "patrol_history.jsonl").run(sent)
        print(f"score={rep.score} confidence={rep.confidence} findings={len(rep.findings)}")
        for f in rep.findings:
            print(f"  [{f.severity}] {f.check}: {f.message}")
    elif args.cmd == "maintain":
        shelved = ledger.auto_shelve()
        print(f"auto-shelved {len(shelved)} stale drafts")
        for x in ledger.weekly_review():
            print(f"review: {x.id} {x.wrong} => {x.right}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
