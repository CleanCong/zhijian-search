"""候选级轨迹持久化。

一个任务一行，payload 是该任务全部候选的 JSON。

为什么独立成表而不是塞进 trace_events：
  单任务候选可达数百条，塞进 trace 的 detail 会把这行撑到几百 KB，
  每次查某个阶段的耗时都要把它读出来。按任务聚合单独存，读取才可控。

字段口径与四态的映射见 knowledge/candidate_trace.py。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from storage.database import get_conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CandidateRepository:
    def save(self, task_id: str, package_id: str | None, payload: dict) -> None:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO candidate_traces (task_id, package_id, payload, created_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(task_id) DO UPDATE SET "
                "package_id=excluded.package_id, payload=excluded.payload, created_at=excluded.created_at",
                (task_id, package_id, json.dumps(payload, ensure_ascii=False), _now()),
            )

    def get(self, task_id: str) -> dict | None:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT task_id, package_id, payload, created_at FROM candidate_traces WHERE task_id = ?",
                (task_id,),
            )
            row = cur.fetchone()
        if not row:
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            return None
        return {
            "task_id": row["task_id"],
            "package_id": row["package_id"],
            "created_at": row["created_at"],
            **_fill_package(payload, row["package_id"]),
        }

    def get_by_package(self, package_id: str) -> dict | None:
        """一个包可能被多个任务复用；取最近一次写入的轨迹。"""
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT task_id, package_id, payload, created_at FROM candidate_traces "
                "WHERE package_id = ? ORDER BY created_at DESC LIMIT 1",
                (package_id,),
            )
            row = cur.fetchone()
        if not row:
            return None
        return {
            "task_id": row["task_id"],
            "package_id": row["package_id"],
            "created_at": row["created_at"],
            **_fill_package(json.loads(row["payload"]), row["package_id"]),
        }


def _fill_package(payload: dict, package_id: str | None) -> dict:
    """payload 里的 package_id 为空时用表字段补上。

    早期写入的 payload 没带 package_id（只存在列里），如果直接展开 payload
    会把表字段覆盖成 None，接口就返回 package_id=null。
    """
    if not payload.get("package_id") and package_id:
        payload = {**payload, "package_id": package_id}
    return payload


candidate_repo = CandidateRepository()
