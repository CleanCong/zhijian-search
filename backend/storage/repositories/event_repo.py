"""埋点事件持久化（内测最小集）。

只做「存 + 按事件名计数」，不接第三方分析平台。
事件的语义与白名单在 services/event_service.py，这一层不校验合法性。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from storage.database import get_conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventRepository:
    def add_many(self, events: list[dict]) -> int:
        """events 每项需含 event_name，其余可选。返回写入条数。"""
        if not events:
            return 0
        rows = [
            (
                e["event_name"],
                e.get("session_id"),
                e.get("task_id"),
                e.get("package_id"),
                json.dumps(e.get("props") or {}, ensure_ascii=False),
                e.get("client_ts"),
                _now(),
            )
            for e in events
        ]
        with get_conn() as conn:
            conn.executemany(
                "INSERT INTO usage_events "
                "(event_name, session_id, task_id, package_id, payload, client_ts, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def summary(self, days: int = 7, recent_limit: int = 20) -> dict:
        since = (datetime.now(timezone.utc) - timedelta(days=max(1, days))).isoformat()
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT event_name, COUNT(*) AS n FROM usage_events "
                "WHERE created_at >= ? GROUP BY event_name ORDER BY n DESC",
                (since,),
            )
            by_name = {row["event_name"]: row["n"] for row in cur.fetchall()}

            cur = conn.execute(
                "SELECT event_name, session_id, task_id, package_id, payload, client_ts, created_at "
                "FROM usage_events ORDER BY id DESC LIMIT ?",
                (max(1, min(200, recent_limit)),),
            )
            recent = [
                {
                    "event": row["event_name"],
                    "session_id": row["session_id"],
                    "task_id": row["task_id"],
                    "package_id": row["package_id"],
                    "props": json.loads(row["payload"] or "{}"),
                    "client_ts": row["client_ts"],
                    "created_at": row["created_at"],
                }
                for row in cur.fetchall()
            ]

        return {
            "days": days,
            "since": since,
            "total": sum(by_name.values()),
            "by_event": by_name,
            "recent": recent,
        }


event_repo = EventRepository()
