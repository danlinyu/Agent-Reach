# -*- coding: utf-8 -*-
"""Tests for Agent Reach CLI."""

import json
import pytest
import requests
from unittest.mock import patch
import agent_reach.cli as cli
from agent_reach.cli import main


class TestCLI:
    def test_version(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            with patch("sys.argv", ["agent-reach", "version"]):
                main()
        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert "Agent Reach v" in captured.out

    def test_no_command_shows_help(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            with patch("sys.argv", ["agent-reach"]):
                main()
        assert exc_info.value.code == 0

    def test_doctor_runs(self, capsys):
        fake_results = {
            "web": {
                "status": "ok",
                "name": "网页",
                "message": "可抓取网页",
                "tier": 0,
                "backends": ["requests"],
            }
        }
        with patch("sys.argv", ["agent-reach", "doctor"]), patch(
            "agent_reach.doctor.check_all", return_value=fake_results
        ), patch("agent_reach.cli._install_skill"):
            main()
        captured = capsys.readouterr()
        assert "Agent Reach" in captured.out
        assert "✅" in captured.out

    def test_doctor_json_skips_skill_install(self, capsys):
        fake_results = {
            "twitter": {
                "status": "warn",
                "name": "Twitter/X 推文",
                "message": "未认证",
                "tier": 1,
                "backends": ["twitter-cli"],
            }
        }
        with patch("sys.argv", ["agent-reach", "doctor", "--channel", "twitter", "--json"]), patch(
            "agent_reach.doctor.check_all", return_value=fake_results
        ), patch("agent_reach.cli._install_skill") as install_skill:
            main()
        captured = capsys.readouterr()
        assert json.loads(captured.out)["twitter"]["status"] == "warn"
        install_skill.assert_not_called()

    def test_sense_store_writes_storage_metadata(self, capsys, tmp_path):
        fake_result = {
            "schema_version": "social_sensing.v1",
            "source": "reddit",
            "query": "dating apps",
            "limit": 1,
            "tool": "rdt",
            "auth_mode": "cookie_or_browser_session",
            "retrieved_at": "2026-06-07T10:00:00+00:00",
            "status": "ok",
            "items": [
                {
                    "source": "reddit",
                    "query": "dating apps",
                    "id": "abc123",
                    "author": "alice",
                    "timestamp": "2026-06-07T09:00:00+00:00",
                    "url": "https://reddit.com/r/apps/comments/abc123",
                    "text": "complaint",
                    "metrics": {"score": 3},
                    "raw_payload": {"id": "abc123"},
                }
            ],
            "raw_text": "",
            "raw_payload": None,
            "error": None,
        }
        db_path = tmp_path / "sense.db"
        with patch(
            "sys.argv",
            [
                "agent-reach",
                "sense",
                "reddit",
                "dating apps",
                "--store",
                "--db",
                str(db_path),
            ],
        ), patch("agent_reach.social_sensing.collect_search", return_value=fake_result):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["storage"]["items_inserted"] == 1
        assert db_path.exists()

    def test_sense_stats_does_not_require_query(self, capsys, tmp_path):
        db_path = tmp_path / "sense.db"
        with patch("sys.argv", ["agent-reach", "sense", "--stats", "--db", str(db_path)]):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["runs"] == 0
        assert payload["items"] == 0

    def test_sense_query_stats_does_not_require_query(self, capsys, tmp_path):
        db_path = tmp_path / "sense.db"
        with patch("sys.argv", ["agent-reach", "sense", "--query-stats", "--db", str(db_path)]):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["queries"] == []

    def test_sense_recent_does_not_require_query(self, capsys, tmp_path):
        db_path = tmp_path / "sense.db"
        with patch("sys.argv", ["agent-reach", "sense", "--recent", "5", "--db", str(db_path)]):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["items"] == []

    def test_sense_batch_dry_run(self, capsys, tmp_path):
        config = tmp_path / "queries.yml"
        config.write_text(
            "limit: 3\nqueries:\n  - platform: reddit\n    query: dating apps\n",
            encoding="utf-8",
        )

        with patch("sys.argv", ["agent-reach", "sense-batch", str(config), "--dry-run"]):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["queries"][0]["platform"] == "reddit"
        assert payload["queries"][0]["limit"] == 3

    def test_sense_batch_stores_runs(self, capsys, tmp_path):
        config = tmp_path / "queries.json"
        config.write_text(
            json.dumps({"queries": [{"platform": "twitter", "query": "dating apps", "limit": 1}]}),
            encoding="utf-8",
        )
        db_path = tmp_path / "sense.db"
        fake_result = {
            "schema_version": "social_sensing.v1",
            "source": "twitter",
            "query": "dating apps",
            "limit": 1,
            "tool": "twitter",
            "auth_mode": "cookie_or_browser_session",
            "retrieved_at": "2026-06-07T10:00:00+00:00",
            "status": "ok",
            "items": [],
            "raw_text": "",
            "raw_payload": None,
            "error": None,
        }

        with patch(
            "sys.argv",
            ["agent-reach", "sense-batch", str(config), "--db", str(db_path)],
        ), patch("agent_reach.social_sensing.collect_search", return_value=fake_result):
            main()

        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert payload["runs"][0]["source"] == "twitter"
        assert payload["stats"]["runs"] == 1

    def test_parse_twitter_cookie_input_separate_values(self):
        auth_token, ct0 = cli._parse_twitter_cookie_input("token123 ct0abc")
        assert auth_token == "token123"
        assert ct0 == "ct0abc"

    def test_parse_twitter_cookie_input_cookie_header(self):
        auth_token, ct0 = cli._parse_twitter_cookie_input(
            "auth_token=token123; ct0=ct0abc; other=value"
        )
        assert auth_token == "token123"
        assert ct0 == "ct0abc"


class TestCheckUpdateRetry:
    def test_retry_timeout_classification(self):
        sleeps = []

        def fake_sleep(seconds):
            sleeps.append(seconds)

        with patch("requests.get", side_effect=requests.exceptions.Timeout("timed out")):
            resp, err, attempts = cli._github_get_with_retry(
                "https://api.github.com/test",
                timeout=1,
                retries=3,
                sleeper=fake_sleep,
            )

        assert resp is None
        assert err == "timeout"
        assert attempts == 3
        assert sleeps == [1, 2]

    def test_retry_dns_classification(self):
        error = requests.exceptions.ConnectionError("getaddrinfo failed for api.github.com")
        with patch("requests.get", side_effect=error):
            resp, err, attempts = cli._github_get_with_retry(
                "https://api.github.com/test",
                retries=1,
                sleeper=lambda _x: None,
            )
        assert resp is None
        assert err == "dns"
        assert attempts == 1

    def test_retry_rate_limit_then_success(self):
        sleeps = []

        class R:
            def __init__(self, code, payload=None, headers=None):
                self.status_code = code
                self._payload = payload or {}
                self.headers = headers or {}

            def json(self):
                return self._payload

        sequence = [
            R(429, headers={"Retry-After": "3"}),
            R(200, payload={"tag_name": "v1.4.0"}),
        ]

        with patch("requests.get", side_effect=sequence):
            resp, err, attempts = cli._github_get_with_retry(
                "https://api.github.com/test",
                retries=3,
                sleeper=lambda s: sleeps.append(s),
            )

        assert err is None
        assert resp is not None
        assert resp.status_code == 200
        assert attempts == 2
        assert sleeps == [3.0]

    def test_classify_rate_limit_from_403(self):
        class R:
            status_code = 403
            headers = {"X-RateLimit-Remaining": "0"}

            @staticmethod
            def json():
                return {"message": "API rate limit exceeded"}

        assert cli._classify_github_response_error(R()) == "rate_limit"

    def test_check_update_reports_classified_error(self, capsys):
        with patch("agent_reach.cli._github_get_with_retry", return_value=(None, "timeout", 3)):
            result = cli._cmd_check_update()

        captured = capsys.readouterr()
        assert result == "error"
        assert "网络超时" in captured.out
        assert "已重试 3 次" in captured.out
