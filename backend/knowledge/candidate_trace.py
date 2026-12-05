"""候选级轨迹：回答「这条候选在哪一环被丢、为什么」。

## 为什么需要它

系统的现有 Trace 只到「候选 80 对，分析 36 对，44 对超预算」这种汇总。
A 要测漏召回时，需要知道**具体哪条 Evidence 被哪一环丢掉**，
否则只能标「已召回的里哪些相关」，永远测不出漏召回。

## 四态与两层的映射

任务书定义的四态，实际发生在两个层次，不能混成一套枚举：

检索层（query × channel 槽位）
    found          该次检索返回了结果
    empty          检索执行了但 0 条 —— 这是「没找到」
    failed         渠道报错 —— 这也是「没找到」，但要与空结果区分
    not_executed   计划内但超预算未执行 —— 这是「没去搜」，不是没找到

配对层（claim × evidence）
    not_found      「没找到」：不伪造候选记录，只体现在检索槽位 empty/failed
                   与 claims_without_candidates 上
    filtered       「找到但被过滤」：direct_answer / 相关度低于阈值 / Top-N 截断
    not_analyzed   「找到但没分析」：Claim 未入选 12 条上限 / 关系分析预算耗尽
    analyzed_not_supporting  「分析后不支持」：mentions（无关）或 refutes（反向）
    analyzed_supporting      「分析后支持」：supports / supplements
                   （任务书四态是问题视角，支持项也必须占一个状态位，否则对账永远少一块）

对账：filtered + not_analyzed + analyzed_not_supporting + analyzed_supporting
      == claims × evidences。
这条等式是 A 验收时最容易发现漏记的地方，所以每次生成都算一遍放进 payload。

## 不做什么

不改 KnowledgePackage 字段、不改 /api 既有返回结构、不触发额外模型调用。
所有插桩都是可选参数：不传 ledger 时行为与原来完全一致。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

TRACE_VERSION = "v1"

# 「没找到」是检索层的结果，不伪造候选记录（任务书 C-1 明确要求）。
# 它不进入配对态，只以槽位计数与「无候选 Claim」的形式存在。
STATE_NOT_FOUND = "not_found"

STATE_FILTERED = "filtered"
STATE_NOT_ANALYZED = "not_analyzed"
# 任务书口径：已分析但没有形成支持关系（含 mentions 与 refutes）
STATE_NO_SUPPORT = "analyzed_not_supporting"
# 任务书四态是「丢失/不支持」的问题视角，支持项不属于问题态；
# 但为了对账必须给它一个状态位，否则四类之和永远少一块。
STATE_SUPPORTED = "analyzed_supporting"

PAIR_STATES = (STATE_FILTERED, STATE_NOT_ANALYZED, STATE_NO_SUPPORT, STATE_SUPPORTED)

# 早期版本用过 no_support / supported 两个名字，读取旧轨迹时归一。
STATE_ALIASES = {
    "no_support": STATE_NO_SUPPORT,
    "supported": STATE_SUPPORTED,
    "not_found": STATE_NOT_FOUND,
}

# 检索槽位状态
SLOT_FOUND = "found"
SLOT_EMPTY = "empty"
SLOT_FAILED = "failed"
SLOT_NOT_EXECUTED = "not_executed"

# 明细上限。真实包 24 Claim × 26 Evidence = 624 对，全量存约 75KB；
# 超过这个量说明包异常大，此时保明细没意义，转成只留计数。
MAX_RECORDS = 5000


def classify_relation(relation: str | None) -> str:
    """把分析后的关系映射到配对层状态。

    refutes 归入 analyzed_not_supporting 是**任务书口径**（「分析后不支持：无关或 refutes」），
    但记录里保留原始 relation，避免读的人把「反驳」误当成「无关」。
    """
    if relation in ("supports", "supplements"):
        return STATE_SUPPORTED
    return STATE_NO_SUPPORT


@dataclass
class CandidateLedger:
    """一次构建的候选记录器。线程内使用，不跨任务复用。"""

    task_id: str | None = None
    package_id: str | None = None
    _records: dict[tuple[str, str], dict] = field(default_factory=dict)
    _state_counts: Counter = field(default_factory=Counter)
    _filter_reasons: Counter = field(default_factory=Counter)
    _defer_reasons: Counter = field(default_factory=Counter)
    _relation_counts: Counter = field(default_factory=Counter)
    retrieval_slots: list[dict] = field(default_factory=list)
    claims_without_candidates: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    truncated: bool = False

    # ---------- 检索层 ----------

    def record_slot(self, query: str, channel: str, count: int,
                    error: str | None = None) -> None:
        if error:
            state = SLOT_FAILED
        elif count > 0:
            state = SLOT_FOUND
        else:
            state = SLOT_EMPTY
        self.retrieval_slots.append({
            "query": query,
            "channel": channel,
            "state": state,
            "count": count,
            "error": (error or "")[:120] or None,
        })

    def record_slot_not_executed(self, query: str, channel: str) -> None:
        self.retrieval_slots.append({
            "query": query,
            "channel": channel,
            "state": SLOT_NOT_EXECUTED,
            "count": 0,
            "error": None,
        })

    # ---------- 配对层 ----------

    def _put(self, claim_id: str, evidence_id: str, state: str, *,
             stage: str, drop_stage: str | None = None,
             drop_reason: str | None = None, score: float | None = None,
             relation: str | None = None, review_status: str | None = None) -> None:
        key = (claim_id, evidence_id)
        previous = self._records.get(key)
        if previous is not None:
            # 同一对只会前进不会回退：filtered → not_analyzed → analyzed
            order = {STATE_FILTERED: 0, STATE_NOT_ANALYZED: 1,
                     STATE_NO_SUPPORT: 2, STATE_SUPPORTED: 2}
            if order.get(previous["state"], 0) > order.get(state, 0):
                return
            self._state_counts[previous["state"]] -= 1
            if previous["state"] == STATE_FILTERED and previous.get("drop_reason"):
                self._filter_reasons[previous["drop_reason"]] -= 1

        if len(self._records) >= MAX_RECORDS and key not in self._records:
            self.truncated = True
            self._state_counts[state] += 1
            return

        self._records[key] = {
            "claim_id": claim_id,
            "evidence_id": evidence_id,
            "state": state,
            "stage": stage,
            "drop_stage": drop_stage,
            "drop_reason": drop_reason,
            "score": round(score, 4) if isinstance(score, (int, float)) else None,
            "relation": relation,
            "review_status": review_status,
        }
        self._state_counts[state] += 1
        # filter_reasons 只统计「被过滤」，未分析的原因在 defer_reasons 里，
        # 两边混写会让 A 把「预算没轮到」误读成「相关度过滤掉了」。
        if state == STATE_FILTERED and drop_reason:
            self._filter_reasons[drop_reason] += 1

    def record_filtered(self, claim_id: str, evidence_id: str, *,
                        stage: str, reason: str, score: float | None = None) -> None:
        """找到但被过滤。reason 是机器可读的原因码。"""
        self._put(claim_id, evidence_id, STATE_FILTERED,
                  stage=stage, drop_stage=stage, drop_reason=reason, score=score)

    def record_pooled(self, claim_id: str, evidence_id: str, *,
                      score: float | None = None) -> None:
        """进入候选池，尚未判定是否分析。先记为「未分析」，分析后覆盖。

        不记 drop_reason —— 它不是「被丢弃」，只是还没走到判断；
        给它编一个原因会让 filter_reasons 里多出无意义的项。
        """
        self._put(claim_id, evidence_id, STATE_NOT_ANALYZED,
                  stage="candidate_pool", score=score)

    def record_not_analyzed(self, claim_id: str, evidence_id: str, *,
                            reason: str, score: float | None = None,
                            stage: str = "matcher") -> None:
        self._put(claim_id, evidence_id, STATE_NOT_ANALYZED,
                  stage=stage, drop_stage=stage, drop_reason=reason, score=score)
        self._defer_reasons[reason] += 1

    def record_analyzed(self, claim_id: str, evidence_id: str, *,
                        relation: str, review_status: str | None = None,
                        score: float | None = None) -> None:
        state = classify_relation(relation)
        self._put(claim_id, evidence_id, state,
                  stage="relation_analysis", relation=relation,
                  review_status=review_status, score=score)
        self._relation_counts[relation or "unknown"] += 1

    def mark_claims_without_candidates(self, claim_ids: list[str]) -> None:
        self.claims_without_candidates = list(dict.fromkeys(claim_ids))

    # ---------- 输出 ----------

    def counts(self) -> dict:
        counts = {state: self._state_counts.get(state, 0) for state in PAIR_STATES}
        counts["pairs_total"] = sum(counts.values())
        counts["reconciled"] = True      # 覆盖完整时由调用方校验
        return counts

    def reconcile(self, claim_count: int, evidence_count: int) -> dict:
        """用 claims × evidences 校验四类之和是否等于总对数。"""
        expected = max(0, claim_count) * max(0, evidence_count)
        actual = sum(self._state_counts.get(s, 0) for s in PAIR_STATES)
        slot_counts = Counter(s["state"] for s in self.retrieval_slots)
        return {
            "pairs_expected": expected,
            "pairs_recorded": actual,
            "reconciled": actual == expected,
            "truncated": self.truncated,
            "retrieval": {
                SLOT_FOUND: slot_counts.get(SLOT_FOUND, 0),
                SLOT_EMPTY: slot_counts.get(SLOT_EMPTY, 0),
                SLOT_FAILED: slot_counts.get(SLOT_FAILED, 0),
                SLOT_NOT_EXECUTED: slot_counts.get(SLOT_NOT_EXECUTED, 0),
            },
        }

    def to_payload(self, claim_count: int = 0, evidence_count: int = 0) -> dict:
        counts = self.counts()
        check = self.reconcile(claim_count, evidence_count)
        counts["reconciled"] = check["reconciled"]
        return {
            "version": TRACE_VERSION,
            "task_id": self.task_id,
            "package_id": self.package_id,
            "counts": counts,
            "filter_reasons": {k: v for k, v in self._filter_reasons.items() if v > 0},
            "defer_reasons": {k: v for k, v in self._defer_reasons.items() if v > 0},
            "relation_counts": dict(self._relation_counts),
            "retrieval": {
                "slots": self.retrieval_slots,
                "counts": check["retrieval"],
            },
            # 任务书四态里的「没找到」单独放在这里：
            # 槽位（query×channel）与 Claim 是两种量纲，不能相加成一个数。
            "not_found": {
                "retrieval_empty_slots": check["retrieval"].get(SLOT_EMPTY, 0),
                "retrieval_failed_slots": check["retrieval"].get(SLOT_FAILED, 0),
                "claims_without_candidates": len(self.claims_without_candidates),
            },
            "claims_without_candidates": self.claims_without_candidates,
            "notes": self.notes,
            "truncated": check["truncated"],
            "pairs_expected": check["pairs_expected"],
            "pairs_recorded": check["pairs_recorded"],
            "candidates": list(self._records.values()),
        }


def _norm_state(value: str | None) -> str | None:
    return STATE_ALIASES.get(value, value) if value else value


def filter_payload(payload: dict, *, state: str | None = None,
                   claim_id: str | None = None,
                   limit: int = 200, offset: int = 0) -> dict:
    """按状态/Claim 过滤候选明细，供查询接口使用。

    兼容旧轨迹：早期写入的是 no_support / supported，
    这里把查询条件和输出都归一到任务书口径。
    """
    items = payload.get("candidates") or []
    if state:
        wanted = _norm_state(state)
        items = [c for c in items if _norm_state(c.get("state")) == wanted]
    if claim_id:
        items = [c for c in items if c.get("claim_id") == claim_id]
    total = len(items)
    start = max(0, offset)
    end = start + max(1, min(1000, limit))

    raw_counts = payload.get("counts") or {}
    counts = {_norm_state(k) or k: v for k, v in raw_counts.items()}
    retrieval = payload.get("retrieval") or {}
    slot_counts = retrieval.get("counts") or {}
    # 旧轨迹没有 not_found 段：用检索槽位与无候选 Claim 现算一份，
    # 免得 A 在两类任务上写两套判空逻辑。
    not_found = payload.get("not_found") or {
        "retrieval_empty_slots": slot_counts.get(SLOT_EMPTY, 0),
        "retrieval_failed_slots": slot_counts.get(SLOT_FAILED, 0),
        "claims_without_candidates": len(payload.get("claims_without_candidates") or []),
    }
    return {
        "version": payload.get("version"),
        "task_id": payload.get("task_id"),
        "package_id": payload.get("package_id"),
        "counts": counts,
        "filter_reasons": payload.get("filter_reasons"),
        "defer_reasons": payload.get("defer_reasons"),
        "relation_counts": payload.get("relation_counts"),
        "retrieval": retrieval or None,
        "not_found": not_found,
        "claims_without_candidates": payload.get("claims_without_candidates"),
        "reconciled": counts.get("reconciled"),
        "matched": total,
        "offset": start,
        "limit": end - start,
        "candidates": [
            {**c, "state": _norm_state(c.get("state"))} for c in items[start:end]
        ],
    }
