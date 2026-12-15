# SPDX-License-Identifier: MIT
from datetime import datetime, timedelta

from self_correcting_agent.embedding import HashingEmbedder, cosine, dice
from self_correcting_agent.ledger import Ledger
from self_correcting_agent.memory import MemoryStore, recency_score

NOW = datetime(2026, 1, 10, 12, 0)


def test_hashing_embedder_is_deterministic_and_normalised():
    e = HashingEmbedder()
    a, b = e.embed("hello world"), e.embed("hello world")
    assert a == b and len(a) == 384
    assert abs(sum(x * x for x in a) - 1) < 1e-9


def test_similar_texts_closer_than_unrelated():
    e = HashingEmbedder()
    q = e.embed("how do I reset my password")
    near = e.embed("how can I reset the password")
    far = e.embed("the quarterly revenue chart")
    assert cosine(q, near) > cosine(q, far) + 0.2


def test_dice_bounds():
    assert dice("abc def", "abc def") == 1.0
    assert dice("", "x") == 0.0


def test_recency_half_life_72h():
    assert abs(recency_score((NOW - timedelta(hours=72)).isoformat(), NOW) - 0.5) < 1e-9
    assert recency_score(NOW.isoformat(), NOW) == 1.0


def test_relevance_beats_recency_for_matching_query():
    m = MemoryStore()
    m.add("user prefers short answers with code examples", now=NOW - timedelta(days=30))
    m.add("the weather was cloudy on tuesday", now=NOW)
    top = m.retrieve("short answers with code", k=1, now=NOW)[0]
    assert "short answers" in top.item.text


def test_importance_and_recency_contribute():
    m = MemoryStore()
    m.add("same topic note alpha", importance=0.1, now=NOW - timedelta(days=20))
    m.add("same topic note beta", importance=0.9, now=NOW)
    res = m.retrieve("same topic note", k=2, now=NOW)
    assert "beta" in res[0].item.text


def test_mmr_avoids_near_duplicates():
    m = MemoryStore()
    for _ in range(3):
        m.add("the deploy script fails on the staging server", now=NOW)
    m.add("the staging database needs a migration", now=NOW)
    res = m.retrieve("staging server deploy problem", k=2, now=NOW, mmr_lambda=0.5)
    texts = [r.item.text for r in res]
    assert len(set(texts)) == 2  # not two copies of the same line


def test_lessons_share_the_index_and_indexing_is_idempotent(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.add("opens with a comfort template", "answer the question", draft=False, now=NOW)
    m = MemoryStore()
    assert m.index_lessons(led, now=NOW) == 1
    assert m.index_lessons(led, now=NOW) == 0
    hit = m.retrieve("comfort template opening", k=1, now=NOW, kinds=["lesson"])[0]
    assert hit.item.kind == "lesson"


def test_persistence_roundtrip(tmp_path):
    p = tmp_path / "mem.jsonl"
    m = MemoryStore(p)
    m.add("remember the milk", now=NOW)
    m2 = MemoryStore(p)
    assert [i.text for i in m2.items] == ["remember the milk"] and m2.items[0].vector
