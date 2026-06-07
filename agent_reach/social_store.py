# -*- coding: utf-8 -*-
"""SQLite storage for social sensing results."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional


DEFAULT_DB_PATH = Path.home() / ".agent-reach" / "social-sensing.db"


def default_db_path() -> Path:
    return DEFAULT_DB_PATH


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _item_key(item: Dict[str, Any]) -> str:
    source = item.get("source") or ""
    stable_id = item.get("id") or item.get("url")
    if stable_id:
        return f"{source}:{stable_id}"
    text = item.get("text") or _json_dumps(item.get("raw_payload") or item)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{source}:sha256:{digest}"


class SocialStore:
    """Persist social sensing runs and deduplicated items."""

    def __init__(self, db_path: Optional[str | Path] = None):
        self.db_path = Path(db_path).expanduser() if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self):
        self.conn.close()

    def _init_schema(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sensing_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                query TEXT NOT NULL,
                tool TEXT NOT NULL,
                status TEXT NOT NULL,
                retrieved_at TEXT NOT NULL,
                raw_result_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sensing_items (
                item_key TEXT PRIMARY KEY,
                run_id INTEGER NOT NULL REFERENCES sensing_runs(id),
                source TEXT NOT NULL,
                query TEXT NOT NULL,
                item_id TEXT,
                author TEXT,
                timestamp TEXT,
                url TEXT,
                text TEXT,
                metrics_json TEXT NOT NULL,
                raw_payload_json TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_sensing_items_source_query
                ON sensing_items(source, query);
            CREATE INDEX IF NOT EXISTS idx_sensing_items_timestamp
                ON sensing_items(timestamp);
            """
        )
        self.conn.commit()

    def save_result(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Save a normalized result envelope and deduplicate item rows."""
        cur = self.conn.execute(
            """
            INSERT INTO sensing_runs
                (source, query, tool, status, retrieved_at, raw_result_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                result.get("source") or "",
                result.get("query") or "",
                result.get("tool") or "",
                result.get("status") or "",
                result.get("retrieved_at") or "",
                _json_dumps(result),
            ),
        )
        run_id = int(cur.lastrowid)
        inserted = 0
        duplicates = 0

        for item in result.get("items") or []:
            key = _item_key(item)
            metrics_json = _json_dumps(item.get("metrics") or {})
            raw_payload_json = _json_dumps(item.get("raw_payload") or {})
            existing = self.conn.execute(
                "SELECT item_key FROM sensing_items WHERE item_key = ?",
                (key,),
            ).fetchone()
            if existing:
                duplicates += 1
                self.conn.execute(
                    """
                    UPDATE sensing_items
                    SET last_seen_at = ?, run_id = ?, query = ?
                    WHERE item_key = ?
                    """,
                    (result.get("retrieved_at") or "", run_id, item.get("query") or "", key),
                )
                continue

            inserted += 1
            self.conn.execute(
                """
                INSERT INTO sensing_items (
                    item_key, run_id, source, query, item_id, author, timestamp,
                    url, text, metrics_json, raw_payload_json, first_seen_at, last_seen_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    run_id,
                    item.get("source") or "",
                    item.get("query") or "",
                    item.get("id"),
                    item.get("author"),
                    item.get("timestamp"),
                    item.get("url"),
                    item.get("text"),
                    metrics_json,
                    raw_payload_json,
                    result.get("retrieved_at") or "",
                    result.get("retrieved_at") or "",
                ),
            )

        self.conn.commit()
        return {
            "db_path": str(self.db_path),
            "run_id": run_id,
            "items_seen": len(result.get("items") or []),
            "items_inserted": inserted,
            "items_duplicate": duplicates,
        }

    def stats(self) -> Dict[str, Any]:
        runs = self.conn.execute("SELECT COUNT(*) AS n FROM sensing_runs").fetchone()["n"]
        items = self.conn.execute("SELECT COUNT(*) AS n FROM sensing_items").fetchone()["n"]
        by_source = [
            dict(row)
            for row in self.conn.execute(
                "SELECT source, COUNT(*) AS items FROM sensing_items GROUP BY source ORDER BY source"
            ).fetchall()
        ]
        return {"db_path": str(self.db_path), "runs": runs, "items": items, "by_source": by_source}

    def query_stats(self) -> Dict[str, Any]:
        rows = [
            dict(row)
            for row in self.conn.execute(
                """
                SELECT source, query, COUNT(*) AS items, MAX(last_seen_at) AS last_seen_at
                FROM sensing_items
                GROUP BY source, query
                ORDER BY last_seen_at DESC, items DESC
                """
            ).fetchall()
        ]
        return {"db_path": str(self.db_path), "queries": rows}

    def recent_items(self, limit: int = 20) -> Dict[str, Any]:
        rows = [
            dict(row)
            for row in self.conn.execute(
                """
                SELECT source, query, author, timestamp, url, text, metrics_json, last_seen_at
                FROM sensing_items
                ORDER BY last_seen_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        ]
        for row in rows:
            row["metrics"] = json.loads(row.pop("metrics_json") or "{}")
        return {"db_path": str(self.db_path), "items": rows}
