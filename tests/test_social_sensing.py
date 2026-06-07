# -*- coding: utf-8 -*-
"""Tests for normalized social sensing collectors."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from agent_reach.social_sensing import collect_search


def _cp(stdout="", stderr="", returncode=0):
    return subprocess.CompletedProcess(["tool"], returncode, stdout, stderr)


def test_collect_search_reports_missing_tool(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _tool: None)

    result = collect_search("twitter", "agent reach")

    assert result["status"] == "error"
    assert result["source"] == "twitter"
    assert "Missing required tool" in result["error"]


def test_collect_search_normalizes_json_payload(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda tool: f"/usr/bin/{tool}")
    payload = {
        "items": [
            {
                "author": "alice",
                "created_at": "2026-06-07T10:00:00Z",
                "url": "https://x.com/alice/status/1",
                "text": "Agent Reach is useful",
                "likes": 7,
            }
        ]
    }
    runner = Mock(return_value=_cp(stdout=json.dumps(payload)))

    result = collect_search("twitter", "agent reach", limit=5, runner=runner)

    assert result["status"] == "ok"
    assert result["schema_version"] == "social_sensing.v1"
    assert result["tool"] == "twitter"
    assert result["items"][0]["author"] == "alice"
    assert result["items"][0]["metrics"] == {"likes": 7}
    runner.assert_called_once()
    assert runner.call_args.args[0] == ["twitter", "search", "agent reach", "--max", "5", "--json"]


def test_collect_search_preserves_text_output(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda tool: f"/usr/bin/{tool}")
    runner = Mock(return_value=_cp(stdout="plain CLI output"))

    result = collect_search("reddit", "app ideas", runner=runner)

    assert result["status"] == "ok"
    assert result["raw_text"] == "plain CLI output"
    assert result["raw_payload"] is None
    assert result["items"] == []


def test_collect_search_rejects_unknown_platform():
    with pytest.raises(ValueError, match="Unsupported platform"):
        collect_search("mastodon", "agent reach")
