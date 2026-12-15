# SPDX-License-Identifier: MIT
"""self_correcting_agent: turn user corrections into rules that keep working.

Core pieces
-----------
- ledger:     append-only lesson ledger (draft -> live -> shelved/retired/merged)
- capture:    complaint capture with similarity dedupe
- memory:     retrieval scoring (relevance + recency + importance, MMR dedupe)
- gate:       pre-send lint that blocks drafts violating live rules
- patrol:     periodic scan, effectiveness tracking, health score
- regression: every rule can compile to a must-fail case
- review:     package a system for another model's review, merge back safely
"""

from .ledger import Ledger, Lesson, STATUSES
from .capture import Capture, CaptureResult
from .memory import MemoryStore, MemoryItem
from .gate import PreSendGate, Verdict, Violation
from .patrol import Patrol, PatrolReport
from .regression import RegressionCase, run_regression, cases_from_ledger
from .embedding import HashingEmbedder, get_embedder, cosine

__all__ = [
    "Ledger", "Lesson", "STATUSES", "Capture", "CaptureResult", "MemoryStore",
    "MemoryItem", "PreSendGate", "Verdict", "Violation", "Patrol", "PatrolReport",
    "RegressionCase", "run_regression", "cases_from_ledger", "HashingEmbedder",
    "get_embedder", "cosine",
]
__version__ = "0.1.0"
