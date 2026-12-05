"""候选轨迹的四态映射与对账。

对账等式是这个模块最容易被写坏的地方：
少记一条候选不会报错，只会让 A 统计时数字对不上，
所以这里把「四类之和 == claims × evidences」单独立一条用例。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from knowledge.candidate_trace import (  # noqa: E402
    STATE_FILTERED,
    STATE_NO_SUPPORT,
    STATE_NOT_ANALYZED,
    STATE_SUPPORTED,
    CandidateLedger,
    classify_relation,
    filter_payload,
)


def test_classify_relation_maps_four_states():
    assert classify_relation("supports") == STATE_SUPPORTED
    assert classify_relation("supplements") == STATE_SUPPORTED
    # refutes 归入「分析后不支持」是任务书口径，但 relation 原值要保留
    assert classify_relation("refutes") == STATE_NO_SUPPORT
    assert classify_relation("mentions") == STATE_NO_SUPPORT
    assert classify_relation(None) == STATE_NO_SUPPORT


def test_filter_reasons_are_counted_separately():
    ledger = CandidateLedger(task_id="task_x")
    ledger.record_filtered("cl1", "ev1", stage="retrieval_filter", reason="direct_answer")
    ledger.record_filtered("cl1", "ev2", stage="relevance_filter",
                           reason="below_threshold", score=0.05)
    ledger.record_filtered("cl1", "ev3", stage="top_n_cut", reason="top_n", score=0.9)

    counts = ledger.counts()
    assert counts[STATE_FILTERED] == 3
    assert ledger.to_payload(1, 3)["filter_reasons"] == {
        "direct_answer": 1, "below_threshold": 1, "top_n": 1,
    }


def test_pooled_then_analyzed_replaces_state_not_adds():
    ledger = CandidateLedger(task_id="task_x")
    ledger.record_pooled("cl1", "ev1", score=0.88)
    assert ledger.counts()[STATE_NOT_ANALYZED] == 1

    ledger.record_analyzed("cl1", "ev1", relation="supports",
                           review_status="accepted", score=0.88)
    counts = ledger.counts()
    assert counts[STATE_SUPPORTED] == 1
    # 覆盖而不是叠加：一对候选只能占一个状态位
    assert counts[STATE_NOT_ANALYZED] == 0
    assert counts["pairs_total"] == 1


def test_reconcile_equals_claims_times_evidences():
    ledger = CandidateLedger(task_id="task_x")
    # 2 个 Claim × 3 条 Evidence = 6 对
    ledger.record_filtered("cl1", "ev1", stage="relevance_filter",
                           reason="below_threshold", score=0.01)
    ledger.record_pooled("cl1", "ev2", score=0.7)
    ledger.record_analyzed("cl1", "ev2", relation="supports", review_status="accepted")
    ledger.record_pooled("cl1", "ev3", score=0.5)
    ledger.record_not_analyzed("cl1", "ev3", reason="budget")
    ledger.record_filtered("cl2", "ev1", stage="relevance_filter", reason="below_threshold")
    ledger.record_filtered("cl2", "ev2", stage="relevance_filter", reason="below_threshold")
    ledger.record_filtered("cl2", "ev3", stage="relevance_filter", reason="below_threshold")

    payload = ledger.to_payload(claim_count=2, evidence_count=3)
    assert payload["pairs_expected"] == 6
    assert payload["pairs_recorded"] == 6
    assert payload["counts"]["reconciled"] is True
    assert payload["counts"][STATE_FILTERED] == 4
    assert payload["counts"][STATE_SUPPORTED] == 1
    assert payload["counts"][STATE_NOT_ANALYZED] == 1
    assert payload["defer_reasons"] == {"budget": 1}


def test_reconcile_detects_missing_records():
    """少记一对时必须显式不通过，而不是悄悄算成对的。"""
    ledger = CandidateLedger(task_id="task_x")
    ledger.record_filtered("cl1", "ev1", stage="relevance_filter", reason="below_threshold")

    payload = ledger.to_payload(claim_count=2, evidence_count=3)
    assert payload["pairs_expected"] == 6
    assert payload["pairs_recorded"] == 1
    assert payload["counts"]["reconciled"] is False


def test_retrieval_slots_distinguish_empty_failed_and_not_executed():
    ledger = CandidateLedger(task_id="task_x")
    ledger.record_slot("q1", "zhihu", 5)
    ledger.record_slot("q1", "global", 0)
    ledger.record_slot("q2", "zhihu", 0, error="rate limited")
    ledger.record_slot_not_executed("q3", "global")

    slots = ledger.retrieval_slots
    assert [s["state"] for s in slots] == ["found", "empty", "failed", "not_executed"]

    retrieval = ledger.to_payload(0, 0)["retrieval"]["counts"]
    assert retrieval == {"found": 1, "empty": 1, "failed": 1, "not_executed": 1}


def test_filter_payload_by_state_and_claim():
    ledger = CandidateLedger(task_id="task_x")
    ledger.record_filtered("cl1", "ev1", stage="top_n_cut", reason="top_n")
    ledger.record_analyzed("cl1", "ev2", relation="supports")
    ledger.record_filtered("cl2", "ev1", stage="top_n_cut", reason="top_n")
    payload = ledger.to_payload(2, 2)

    only_filtered = filter_payload(payload, state=STATE_FILTERED)
    assert only_filtered["matched"] == 2
    assert all(c["state"] == STATE_FILTERED for c in only_filtered["candidates"])

    only_cl1 = filter_payload(payload, claim_id="cl1")
    assert only_cl1["matched"] == 2

    paged = filter_payload(payload, limit=1, offset=1)
    assert paged["matched"] == 3
    assert len(paged["candidates"]) == 1
