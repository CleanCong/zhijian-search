"""执行轨迹。

记什么：每个阶段的时间、状态，以及该阶段的预算消耗。
为什么：用户问「为什么这条没证据」时，要能回答出
      「候选 80 对，只分析了 36 对，44 对超预算跳过了」——
      而不是只能说「不知道，模型没判」。

`detail` 存 JSON，不同阶段放不同内容：
  retrieving  {evidence_count, merged, raw}
  extracting  {llm_calls, claims, invalid, budget_exhausted}
  building    {relations, accepted, pending, analyzed, deferred, truncated}
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from storage.database import get_conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceRepository:
    def add(self, task_id: str, stage: str, status: str,
            duration_ms: int | None = None, detail: dict | None = None) -> None:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO trace_events (task_id, stage, status, duration_ms, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, stage, status, duration_ms,
                 json.dumps(detail, ensure_ascii=False) if detail else None, _now()),
            )

    def list_by_task(self, task_id: str) -> list[dict]:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT stage, status, duration_ms, detail, created_at "
                "FROM trace_events WHERE task_id = ? ORDER BY id",
                (task_id,),
            )
            rows = cur.fetchall()
        out = []
        for r in rows:
            item = dict(r)
            if item.get("detail"):
                try:
                    item["detail"] = json.loads(item["detail"])
                except (json.JSONDecodeError, TypeError):
                    item["detail"] = None
            out.append(item)
        return out

    def summary(self, task_id: str) -> dict:
        """聚合：总耗时、各阶段、预算快照。

        预算快照是重点：把分散在各阶段的 detail 合成一张表，
        前端技术抽屉直接展示这个。
        """
        events = self.list_by_task(task_id)
        total_ms = sum(e.get("duration_ms") or 0 for e in events)

        budget: dict = {}
        for e in events:
            d = e.get("detail") or {}
            if e["stage"] == "retrieving":
                budget.update({k: d[k] for k in ("evidence_count", "raw", "merged",
                                                 "calls", "queries", "channels",
                                                 "per_channel", "truncated",
                                                 "errors", "failed")
                               if k in d})
            elif e["stage"] == "extracting":
                budget.update({k: d[k] for k in ("llm_calls", "claims", "invalid",
                                                 "budget_exhausted") if k in d})
            elif e["stage"] == "building_knowledge":
                budget.update({k: d[k] for k in ("relations", "accepted", "pending",
                                                 "analyzed", "deferred", "truncated",
                                                 "per_claim_analyzed",
                                                 "per_claim_deferred",
                                                 "claims_without_analysis",
                                                 "not_selected_claim_ids",
                                                 "not_selected_reasons",
                                                 "candidate_allocations",
                                                 "candidate_allocations_total")
                               if k in d})

        return {
            "task_id": task_id,
            "total_duration_ms": total_ms,
            "stages": events,
            "budget": budget,
        }

    def clear(self) -> None:
        with get_conn() as conn:
            conn.execute("DELETE FROM trace_events")


trace_repo = TraceRepository()
