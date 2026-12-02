"""任务持久化。

Task 是 dataclass（不是 Pydantic），这里负责 dataclass ↔ 行的转换。
字段语义与 `services/task_service.py` 的 Task 一一对应。
"""

from __future__ import annotations

import json
from typing import Any

from storage.database import get_conn

_COLUMNS = (
    "task_id", "query", "depth", "status", "progress", "current_stage",
    "message", "stages", "package_id", "script_id", "warnings", "notes", "error",
    "cancelled", "created_at", "updated_at",
)

# 需要 JSON 编解码的列
_JSON_COLUMNS = {"stages", "warnings", "notes", "error"}


def _to_row(task: Any) -> dict:
    row = {}
    for col in _COLUMNS:
        value = getattr(task, col, None)
        if col in _JSON_COLUMNS:
            value = json.dumps(value, ensure_ascii=False) if value is not None else (
                "[]" if col in ("stages", "warnings", "notes") else None
            )
        elif col == "cancelled":
            value = 1 if value else 0
        row[col] = value
    return row


def _from_row(row) -> dict:
    data = dict(row)
    for col in _JSON_COLUMNS:
        raw = data.get(col)
        if raw:
            try:
                data[col] = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                data[col] = [] if col in ("stages", "warnings", "notes") else None
        else:
            data[col] = [] if col in ("stages", "warnings", "notes") else None
    data["cancelled"] = bool(data.get("cancelled"))
    return data


class TaskRepository:
    def save(self, task: Any) -> None:
        row = _to_row(task)
        placeholders = ", ".join("?" for _ in _COLUMNS)
        cols = ", ".join(_COLUMNS)
        updates = ", ".join(f"{c}=excluded.{c}" for c in _COLUMNS if c != "task_id")
        with get_conn() as conn:
            conn.execute(
                f"INSERT INTO tasks ({cols}) VALUES ({placeholders}) "
                f"ON CONFLICT(task_id) DO UPDATE SET {updates}",
                [row[c] for c in _COLUMNS],
            )

    def get(self, task_id: str) -> dict | None:
        with get_conn() as conn:
            cur = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
            row = cur.fetchone()
        return _from_row(row) if row else None

    def update_fields(self, task_id: str, **fields) -> None:
        allowed = {k: v for k, v in fields.items() if k in _COLUMNS and k != "task_id"}
        if not allowed:
            return
        for col in _JSON_COLUMNS & allowed.keys():
            allowed[col] = json.dumps(allowed[col], ensure_ascii=False)
        if "cancelled" in allowed:
            allowed["cancelled"] = 1 if allowed["cancelled"] else 0

        sets = ", ".join(f"{c}=?" for c in allowed)
        with get_conn() as conn:
            conn.execute(
                f"UPDATE tasks SET {sets} WHERE task_id = ?",
                [*allowed.values(), task_id],
            )

    def list_recent(self, limit: int = 20) -> list[dict]:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            )
            return [_from_row(r) for r in cur.fetchall()]

    def delete(self, task_id: str) -> None:
        with get_conn() as conn:
            conn.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))


task_repo = TaskRepository()
