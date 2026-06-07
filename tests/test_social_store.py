# -*- coding: utf-8 -*-
"""Tests for social sensing SQLite storage."""

from agent_reach.social_store import SocialStore


def _result():
    return {
        "source": "reddit",
        "query": "dating apps",
        "tool": "rdt",
        "status": "ok",
        "retrieved_at": "2026-06-07T10:00:00+00:00",
        "items": [
            {
                "source": "reddit",
                "query": "dating apps",
                "id": "abc123",
                "author": "alice",
                "timestamp": "2026-06-07T09:00:00+00:00",
                "url": "https://reddit.com/r/apps/comments/abc123",
                "text": "Dating app complaint",
                "metrics": {"score": 3},
                "raw_payload": {"id": "abc123"},
            }
        ],
    }


def test_store_saves_runs_and_deduplicates_items(tmp_path):
    store = SocialStore(tmp_path / "sense.db")
    try:
        first = store.save_result(_result())
        second = store.save_result(_result())
        stats = store.stats()
    finally:
        store.close()

    assert first["items_inserted"] == 1
    assert first["items_duplicate"] == 0
    assert second["items_inserted"] == 0
    assert second["items_duplicate"] == 1
    assert stats["runs"] == 2
    assert stats["items"] == 1
    assert stats["by_source"] == [{"source": "reddit", "items": 1}]
