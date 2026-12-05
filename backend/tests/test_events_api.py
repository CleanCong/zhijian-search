"""埋点接口与候选查询接口。

两个接口都是给 B / A 用的数据入口，契约一旦漂移，
下游会拿到空数据却以为「没人用」，所以这里把返回结构钉住。
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

os.environ["MOCK_DELAY_SCALE"] = "0"
os.environ["VIBE_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "events_test.db")

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from storage.database import init_db  # noqa: E402
from storage.repositories import candidate_repo  # noqa: E402

P = "/api/v1"


@pytest.fixture(scope="module")
def client():
    init_db()
    with TestClient(main.app) as c:
        yield c


def test_submit_valid_events(client):
    payload = {"events": [
        {"event": "question_submitted", "session_id": "s-1", "task_id": "task_a",
         "props": {"depth": "beginner"}},
        {"event": "source_viewed", "session_id": "s-1", "package_id": "kp_x",
         "props": {"source_type": "zhihu"}},
        {"event": "feedback_submitted", "session_id": "s-1", "props": {"rating": 4}},
    ]}
    r = client.post(f"{P}/events", json=payload)
    assert r.status_code == 202
    body = r.json()
    assert body["success"] is True
    assert body["data"]["accepted"] == 3
    assert body["data"]["rejected"] == []


def test_unknown_event_is_rejected_with_index(client):
    payload = {"events": [
        {"event": "question_submitted", "session_id": "s-2"},
        {"event": "page_scrolled", "session_id": "s-2"},
    ]}
    body = client.post(f"{P}/events", json=payload).json()
    assert body["data"]["accepted"] == 1
    assert body["data"]["rejected"][0]["index"] == 1
    assert "未知事件" in body["data"]["rejected"][0]["reason"]


def test_batch_over_limit_rejected_as_whole(client):
    payload = {"events": [{"event": "question_submitted", "session_id": "s-3"}] * 21}
    body = client.post(f"{P}/events", json=payload).json()
    assert body["data"]["accepted"] == 0
    assert "单批最多" in body["data"]["rejected"][0]["reason"]


def test_props_must_be_object(client):
    payload = {"events": [{"event": "source_viewed", "session_id": "s-4", "props": [1, 2]}]}
    body = client.post(f"{P}/events", json=payload).json()
    assert body["data"]["accepted"] == 0
    assert "props" in body["data"]["rejected"][0]["reason"]


def test_summary_counts_by_event_name(client):
    client.post(f"{P}/events", json={"events": [
        {"event": "source_viewed", "session_id": "s-5"},
        {"event": "source_viewed", "session_id": "s-5"},
    ]})
    body = client.get(f"{P}/events/summary", params={"days": 7, "limit": 10}).json()
    data = body["data"]
    assert data["by_event"]["source_viewed"] >= 2
    assert data["total"] >= 2
    assert "question_submitted" in data["allowed_events"]
    assert all("event" in item for item in data["recent"])


def test_candidates_reads_saved_payload(client):
    ledger_payload = {
        "version": "v1",
        "task_id": "task_cand",
        "package_id": "kp_cand",
        "counts": {"filtered": 1, "not_analyzed": 0, "no_support": 0,
                   "supported": 1, "pairs_total": 2, "reconciled": True},
        "filter_reasons": {"top_n": 1},
        "defer_reasons": {},
        "relation_counts": {"supports": 1},
        "retrieval": {"slots": [], "counts": {"found": 0, "empty": 0,
                                              "failed": 0, "not_executed": 0}},
        "claims_without_candidates": [],
        "notes": [],
        "candidates": [
            {"claim_id": "cl1", "evidence_id": "ev1", "state": "filtered",
             "stage": "top_n_cut", "drop_stage": "top_n_cut",
             "drop_reason": "top_n", "score": 0.4, "relation": None,
             "review_status": None},
            {"claim_id": "cl1", "evidence_id": "ev2", "state": "supported",
             "stage": "relation_analysis", "drop_stage": None, "drop_reason": None,
             "score": 0.8, "relation": "supports", "review_status": "accepted"},
        ],
    }
    candidate_repo.save("task_cand", "kp_cand", ledger_payload)

    body = client.get(f"{P}/generations/task_cand/candidates").json()
    assert body["success"] is True
    assert body["data"]["counts"]["reconciled"] is True
    assert body["data"]["matched"] == 2

    filtered = client.get(
        f"{P}/generations/task_cand/candidates", params={"state": "filtered"}
    ).json()
    assert filtered["data"]["matched"] == 1
    assert filtered["data"]["candidates"][0]["drop_reason"] == "top_n"


def test_candidates_by_package_id(client):
    body = client.get(f"{P}/generations/kp_cand/candidates").json()
    assert body["success"] is True
    assert body["data"]["task_id"] == "task_cand"


def test_candidates_missing_returns_error_envelope(client):
    body = client.get(f"{P}/generations/task_none/candidates").json()
    assert body["success"] is False
    assert body["error"]["code"] == "TASK_NOT_READY"


def test_payload_without_package_id_falls_back_to_column(client):
    """早期写入的 payload 没带 package_id，接口不能因此返回 null。"""
    payload = {
        "version": "v1",
        "counts": {"filtered": 0, "not_analyzed": 0, "no_support": 0,
                   "supported": 0, "pairs_total": 0, "reconciled": True},
        "candidates": [],
    }
    candidate_repo.save("task_old", "kp_old", payload)
    body = client.get(f"{P}/generations/task_old/candidates").json()
    assert body["data"]["package_id"] == "kp_old"


def test_followup_event_alias_is_normalized(client):
    """任务书用 followup_submitted；早期联调写过 followup_asked，必须归一而不是并存。"""
    body = client.post(f"{P}/events", json={"events": [
        {"event": "followup_submitted", "session_id": "s-6"},
        {"event": "followup_asked", "session_id": "s-6"},
    ]}).json()
    assert body["data"]["accepted"] == 2

    summary = client.get(f"{P}/events/summary", params={"days": 7, "limit": 5}).json()["data"]
    assert summary["by_event"]["followup_submitted"] >= 2
    assert "followup_asked" not in summary["by_event"]


def test_candidates_accepts_legacy_state_names(client):
    """旧轨迹里是 no_support，按任务书口径 analyzed_not_supporting 也能查到。"""
    payload = {
        "version": "v1",
        "task_id": "task_legacy",
        "package_id": "kp_legacy",
        "counts": {"filtered": 0, "not_analyzed": 0, "no_support": 1,
                   "supported": 0, "pairs_total": 1, "reconciled": True},
        "not_found": {"retrieval_empty_slots": 1, "retrieval_failed_slots": 0,
                      "claims_without_candidates": 0},
        "candidates": [
            {"claim_id": "cl1", "evidence_id": "ev1", "state": "no_support",
             "stage": "relation_analysis", "relation": "mentions"},
        ],
    }
    candidate_repo.save("task_legacy", "kp_legacy", payload)

    body = client.get(f"{P}/generations/task_legacy/candidates",
                      params={"state": "analyzed_not_supporting"}).json()
    assert body["data"]["matched"] == 1
    assert body["data"]["candidates"][0]["state"] == "analyzed_not_supporting"
    assert body["data"]["counts"]["analyzed_not_supporting"] == 1
    assert body["data"]["not_found"]["retrieval_empty_slots"] == 1
