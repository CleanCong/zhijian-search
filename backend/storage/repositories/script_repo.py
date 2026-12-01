"""Script 持久化。

UNIQUE(package_id, depth) 保证同一包同一档只有一份，
切深度时可以直接命中，不用重新生成。
"""

from __future__ import annotations

import json

from models import Script
from storage.database import get_conn


class ScriptRepository:
    def save(self, script: Script) -> None:
        payload = json.dumps(script.model_dump(mode="json"), ensure_ascii=False)
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO scripts (script_id, package_id, depth, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(package_id, depth) DO UPDATE SET "
                "script_id=excluded.script_id, payload=excluded.payload",
                (script.script_id, script.package_id, script.depth, payload,
                 getattr(script, "created_at", "") or ""),
            )

    def get(self, script_id: str) -> Script | None:
        with get_conn() as conn:
            cur = conn.execute("SELECT payload FROM scripts WHERE script_id = ?", (script_id,))
            row = cur.fetchone()
        return Script.model_validate(json.loads(row["payload"])) if row else None

    def get_by_pkg_depth(self, package_id: str, depth: str) -> Script | None:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT payload FROM scripts WHERE package_id = ? AND depth = ?",
                (package_id, depth),
            )
            row = cur.fetchone()
        return Script.model_validate(json.loads(row["payload"])) if row else None


script_repo = ScriptRepository()
