# -*- coding: utf-8 -*-
"""Normalized social sensing collectors.

The upstream tools are intentionally called directly by agents, but research
workflows need stable envelopes for storage, deduplication, and provenance.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


SUPPORTED_PLATFORMS = {"twitter", "reddit"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _base_result(platform: str, query: str, limit: int, tool: str) -> Dict[str, Any]:
    return {
        "schema_version": "social_sensing.v1",
        "source": platform,
        "query": query,
        "limit": limit,
        "tool": tool,
        "auth_mode": "cookie_or_browser_session",
        "retrieved_at": _utc_now(),
        "status": "ok",
        "items": [],
        "raw_text": "",
        "raw_payload": None,
        "error": None,
    }


def _command_for(platform: str, query: str, limit: int) -> tuple[str, List[str]]:
    if platform == "twitter":
        return "twitter", ["twitter", "search", query, "--max", str(limit), "--json"]
    if platform == "reddit":
        return "rdt", ["rdt", "search", query, "--limit", str(limit), "--json"]
    raise ValueError(f"Unsupported platform: {platform}")


def _normalize_item(platform: str, query: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    author = (
        raw.get("author")
        or raw.get("username")
        or raw.get("user")
        or raw.get("screen_name")
        or raw.get("subreddit")
    )
    timestamp = raw.get("created_at") or raw.get("created") or raw.get("timestamp") or raw.get("date")
    url = raw.get("url") or raw.get("permalink") or raw.get("link")
    text = raw.get("text") or raw.get("full_text") or raw.get("content") or raw.get("body") or raw.get("title") or ""
    metrics = {
        key: raw[key]
        for key in (
            "likes",
            "like_count",
            "replies",
            "reply_count",
            "retweets",
            "retweet_count",
            "quotes",
            "quote_count",
            "score",
            "comments",
            "num_comments",
            "upvote_ratio",
        )
        if key in raw
    }
    return {
        "source": platform,
        "query": query,
        "id": raw.get("id") or raw.get("tweet_id") or raw.get("post_id"),
        "author": author,
        "timestamp": timestamp,
        "url": url,
        "text": text,
        "metrics": metrics,
        "raw_payload": raw,
    }


def _extract_items(platform: str, query: str, payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = (
            payload.get("items")
            or payload.get("results")
            or payload.get("data")
            or payload.get("posts")
            or payload.get("tweets")
            or []
        )
    else:
        rows = []
    if isinstance(rows, dict):
        rows = rows.get("items") or rows.get("results") or []
    if not isinstance(rows, list):
        return []
    return [_normalize_item(platform, query, row) for row in rows if isinstance(row, dict)]


def collect_search(
    platform: str,
    query: str,
    limit: int = 10,
    timeout: int = 30,
    runner=subprocess.run,
) -> Dict[str, Any]:
    """Run a supported social search and return a stable research envelope."""
    platform = platform.lower()
    if platform not in SUPPORTED_PLATFORMS:
        raise ValueError(f"Unsupported platform: {platform}")

    tool, command = _command_for(platform, query, limit)
    result = _base_result(platform, query, limit, tool)

    if not shutil.which(tool):
        result["status"] = "error"
        result["error"] = f"Missing required tool: {tool}"
        return result

    try:
        proc = runner(
            command,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        result["status"] = "error"
        result["error"] = f"Command timed out after {timeout}s"
        return result

    result["returncode"] = proc.returncode
    result["raw_text"] = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if stderr:
        result["stderr"] = stderr
    if proc.returncode != 0:
        result["status"] = "error"
        result["error"] = stderr or result["raw_text"] or f"{tool} exited with {proc.returncode}"
        return result

    try:
        payload: Optional[Any] = json.loads(result["raw_text"]) if result["raw_text"] else None
    except json.JSONDecodeError:
        payload = None
    result["raw_payload"] = payload
    if payload is not None:
        result["items"] = _extract_items(platform, query, payload)
    return result
