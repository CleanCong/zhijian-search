"""缓存索引。

只存「键 → 对象 ID」的映射，不存对象本身。
对象在 knowledge_packages / scripts 表里，缓存只是加速查找。

为什么不直接把包 JSON 也塞进来：
同一个包会被多个缓存键命中（比如不同 query 归一化后相同），
存一份对象、多个键指向它，比每个键存一份副本省空间，也不会出现"两份不一致"。
"""

from __future__ import annotations

from datetime import datetime, timezone

from storage.database import get_conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CacheRepository:
    def get(self, cache_key: str) -> dict | None:
        """查缓存。命中时计数 +1，便于观察命中率。"""
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT cache_key, kind, value, meta, hit_count FROM cache_entries WHERE cache_key = ?",
                (cache_key,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE cache_entries SET hit_count = hit_count + 1 WHERE cache_key = ?",
                (cache_key,),
            )
        return dict(row)

    def put(self, cache_key: str, kind: str, value: str, meta: dict | None = None) -> None:
        import json
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO cache_entries (cache_key, kind, value, meta, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(cache_key) DO UPDATE SET "
                "value=excluded.value, meta=excluded.meta, created_at=excluded.created_at",
                (cache_key, kind, value,
                 json.dumps(meta, ensure_ascii=False) if meta else None, _now()),
            )

    def stats(self) -> dict:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT kind, COUNT(*) as entries, SUM(hit_count) as hits "
                "FROM cache_entries GROUP BY kind"
            )
            return {r["kind"]: {"entries": r["entries"], "hits": r["hits"] or 0}
                    for r in cur.fetchall()}

    def clear(self, kind: str | None = None) -> None:
        with get_conn() as conn:
            if kind:
                conn.execute("DELETE FROM cache_entries WHERE kind = ?", (kind,))
            else:
                conn.execute("DELETE FROM cache_entries")


cache_repo = CacheRepository()
