# SPDX-License-Identifier: MIT
"""One-shot turn tokens: one prepared turn may produce at most one sent reply.

This is the mechanism behind "duplicate pushes never happen twice":
  prepare() -> token      written before drafting
  verify(token)           must be present, unused and fresh before sending
  commit(token)           marks it used; any second send with it is rejected
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

STALE_MINUTES = 20


class TurnGuard:
    def __init__(self, path: str | Path, stale_minutes: int = STALE_MINUTES):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stale = timedelta(minutes=stale_minutes)

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, d: dict) -> None:
        self.path.write_text(json.dumps(d), encoding="utf-8")

    def prepare(self, *, now: Optional[datetime] = None) -> str:
        now = now or datetime.now()
        token = uuid.uuid4().hex
        self._write({"token": token, "issued": now.isoformat(), "used": False})
        return token

    def verify(self, token: Optional[str], *, now: Optional[datetime] = None) -> Optional[str]:
        """Return None if the token is good, else an error code."""
        now = now or datetime.now()
        st = self._read()
        if not token or not st:
            return "no_turn_token"
        if st.get("token") != token:
            return "stale_turn_token"
        if st.get("used"):
            return "reused_turn_token"
        if now - datetime.fromisoformat(st["issued"]) > self.stale:
            return "stale_turn_token"
        return None

    def commit(self, token: str, *, now: Optional[datetime] = None) -> None:
        err = self.verify(token, now=now)
        if err:
            raise ValueError(err)
        st = self._read()
        st["used"] = True
        self._write(st)
