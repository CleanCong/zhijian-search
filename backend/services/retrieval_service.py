"""检索编排：多查询 × 多渠道。

## 为什么要多查询

一个问题往往要拆成几个子问题才好搜。
「2000 元扫地机器人怎么选」→ 拆成「2000 元扫地机器人推荐」「石头 vs 追觅 对比」。

Query Planner 会给出 sub_queries，这里负责真的去搜。

## 为什么要多渠道

    知乎   讲经验、观点、踩坑，适合"真实感受"类问题
    全网   新闻、官网、权威来源，适合"事实/参数/标准"类

两者互补，但不能无条件都调 —— 每次调用都花额度。

## 预算

检索次数 = 查询数 × 渠道数，硬上限 4 次。
超出就截断并记录，不能悄悄多调。

## 失败处理

某个 query 或 channel 失败，不影响其他 —— 收集错误继续跑。
全部失败才抛异常。这样部分成功也能出知识包，标 partial_failed。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from models import Evidence
from retrieval import normalize_batch
from zhihu import CHANNELS, ZhihuError, search

MAX_CALLS = 4
DEFAULT_PER_QUERY = 8


@dataclass
class RetrievalReport:
    queries: list[str] = field(default_factory=list)
    channels: list[str] = field(default_factory=list)
    calls: int = 0
    raw_total: int = 0
    deduped: int = 0          # 去重后条数
    merged: int = 0           # 被合并的重复来源数
    per_channel: dict[str, int] = field(default_factory=dict)
    # 每个 (query, channel) 槽位的执行结果。候选追踪要靠它区分
    # 「搜了但空」「渠道失败」「超预算没搜」——三者在汇总数字里长得一样。
    per_task: list[dict] = field(default_factory=list)
    budget_truncated: bool = False
    # 真错误：渠道失败、全部失败 —— 会让用户拿不全结果
    errors: list[str] = field(default_factory=list)
    # 降级说明：planner 走了规则兜底之类，结果仍然完整但质量可能下降
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "queries": self.queries,
            "channels": self.channels,
            "calls": self.calls,
            "raw_total": self.raw_total,
            "deduped": self.deduped,
            "merged": self.merged,
            "per_channel": self.per_channel,
            "per_task": self.per_task,
            "budget_truncated": self.budget_truncated,
            "errors": self.errors,
            "notes": self.notes,
        }


def retrieve_by_plan(
    plan_obj,
    per_query: int = DEFAULT_PER_QUERY,
    max_calls: int = MAX_CALLS,
    ledger=None,
) -> tuple[list[Evidence], RetrievalReport]:
    """按 Query Planner 的计划检索。

    Planner 的每个 SubQuery 带 target_sources，告诉我们这个子问题该搜哪里。
    比"每个查询都搜所有渠道"省额度，也更准。

    ledger: 可选的候选追踪记录器。传了才记槽位，不传行为不变。
    """
    SOURCE_TO_CHANNEL = {"zhihu": "zhihu", "web": "global", "global": "global"}

    tasks: list[tuple[str, str]] = []
    for sq in sorted(plan_obj.sub_queries, key=lambda x: x.priority):
        for src in sq.target_sources:
            ch = SOURCE_TO_CHANNEL.get(str(src))
            if ch and (sq.query, ch) not in tasks:
                tasks.append((sq.query, ch))

    return _run_tasks(tasks, per_query=per_query, max_calls=max_calls, ledger=ledger)


def retrieve_multi(
    query: str,
    sub_queries: list[str] | None = None,
    channels: tuple[str, ...] = ("zhihu",),
    per_query: int = DEFAULT_PER_QUERY,
    max_calls: int = MAX_CALLS,
    ledger=None,
) -> tuple[list[Evidence], RetrievalReport]:
    """多查询多渠道检索。

    Args:
        query: 主查询，一定检索
        sub_queries: 补充查询，按顺序取，直到用完预算
        channels: 要检索的渠道，默认只搜知乎（省额度）
        per_query: 每个查询每个渠道取几条
        max_calls: 总调用次数上限

    Returns:
        (Evidence 列表, 报告)。全部失败时 Evidence 为空，异常信息在报告里。
    """
    if type(max_calls) is not int or max_calls <= 0:
        raise ValueError(f"max_calls 必须是正整数，收到 {max_calls!r}")
    if type(per_query) is not int or not (1 <= per_query <= 20):
        raise ValueError(f"per_query 必须在 1..20，收到 {per_query!r}")

    for ch in channels:
        if ch not in CHANNELS:
            raise ValueError(f"不支持的渠道 {ch}，可选 {CHANNELS}")

    queries = [query] + [q for q in (sub_queries or []) if q and q.strip() != query.strip()]
    tasks_all = [(q, ch) for q in queries for ch in channels]
    return _run_tasks(tasks_all, per_query=per_query, max_calls=max_calls, ledger=ledger)


def _run_tasks(
    tasks_all: list[tuple[str, str]],
    per_query: int = DEFAULT_PER_QUERY,
    max_calls: int = MAX_CALLS,
    ledger=None,
) -> tuple[list[Evidence], RetrievalReport]:
    """执行 (查询, 渠道) 任务列表，带预算截断。"""
    report = RetrievalReport()
    planned = len(tasks_all)
    if planned > max_calls:
        report.budget_truncated = True
        tasks = tasks_all[:max_calls]
        # 进 notes 不进 errors —— 这是**按预算取舍**，不是渠道失败。
        # 执行的每一次都成功了，只是覆盖面比计划窄。
        # 放 errors 会让「查询多」的问题全都被判成 partial_failed。
        report.notes.append(
            f"检索计划 {planned} 次超过上限 {max_calls} 次，"
            f"按预算执行前 {len(tasks)} 次（未执行的属计划内取舍，非失败）"
        )
        for q, ch in tasks_all[max_calls:]:
            report.per_task.append({
                "query": q, "channel": ch, "count": 0,
                "error": None, "executed": False,
            })
            if ledger is not None:
                ledger.record_slot_not_executed(q, ch)
    else:
        tasks = tasks_all

    report.queries = sorted({q for q, _ in tasks})
    report.channels = sorted({ch for _, ch in tasks})

    all_items: list[dict] = []
    for q, ch in tasks:
        try:
            items = search(q, count=per_query, channel=ch)
            report.calls += 1
            report.raw_total += len(items)
            report.per_channel[ch] = report.per_channel.get(ch, 0) + len(items)
            report.per_task.append({
                "query": q, "channel": ch, "count": len(items),
                "error": None, "executed": True,
            })
            if ledger is not None:
                ledger.record_slot(q, ch, len(items))
            all_items.extend(items)
        except ZhihuError as exc:
            report.calls += 1
            report.errors.append(f"{ch}「{q[:16]}」失败：{str(exc)[:60]}")
            report.per_task.append({
                "query": q, "channel": ch, "count": 0,
                "error": str(exc)[:80], "executed": True,
            })
            if ledger is not None:
                ledger.record_slot(q, ch, 0, error=str(exc))
        except Exception as exc:                       # noqa: BLE001
            report.calls += 1
            report.errors.append(f"{ch}「{q[:16]}」异常：{type(exc).__name__}")
            report.per_task.append({
                "query": q, "channel": ch, "count": 0,
                "error": type(exc).__name__, "executed": True,
            })
            if ledger is not None:
                ledger.record_slot(q, ch, 0, error=type(exc).__name__)

    if not all_items:
        return [], report

    evidences, norm_report = normalize_batch(all_items)
    report.deduped = len(evidences)
    report.merged = getattr(norm_report, "merged", 0)

    return evidences, report
