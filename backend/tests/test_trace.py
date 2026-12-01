"""执行轨迹。

核心：能回答「为什么这条没证据」——
候选多少对、分析了几对、跳过几对、LLM 调了几次。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from storage.database import init_db  # noqa: E402
from storage.repositories import trace_repo  # noqa: E402


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBE_DB_PATH", str(tmp_path / "trace.db"))
    init_db()
    yield
    monkeypatch.delenv("VIBE_DB_PATH", raising=False)


def test_add_and_list():
    trace_repo.add("t1", "retrieving", "completed", 660, {"evidence_count": 10})
    trace_repo.add("t1", "extracting", "completed", 16000, {"llm_calls": 4})

    events = trace_repo.list_by_task("t1")
    assert len(events) == 2
    assert events[0]["stage"] == "retrieving"
    assert events[1]["stage"] == "extracting"
    # detail 要能解析回 dict
    assert events[0]["detail"]["evidence_count"] == 10


def test_list_scoped_by_task():
    trace_repo.add("t1", "retrieving", "completed", 100)
    trace_repo.add("t2", "retrieving", "completed", 200)
    assert len(trace_repo.list_by_task("t1")) == 1


def test_summary_total_duration():
    trace_repo.add("t1", "retrieving", "completed", 660)
    trace_repo.add("t1", "extracting", "completed", 16000)
    trace_repo.add("t1", "building_knowledge", "completed", 50)

    s = trace_repo.summary("t1")
    assert s["total_duration_ms"] == 16710
    assert len(s["stages"]) == 3


def test_summary_budget_merges_stages():
    """预算字段分散在各阶段，summary 要把它们并成一张表。"""
    trace_repo.add("t1", "retrieving", "completed", 660,
                   {"evidence_count": 27, "raw": 32, "merged": 5})
    trace_repo.add("t1", "extracting", "completed", 26000,
                   {"llm_calls": 5, "claims": 22, "invalid": 0, "budget_exhausted": True})
    trace_repo.add("t1", "building_knowledge", "completed", 53,
                   {"relations": 176, "analyzed": 36, "deferred": 140, "truncated": True})

    b = trace_repo.summary("t1")["budget"]
    assert b["evidence_count"] == 27
    assert b["llm_calls"] == 5
    assert b["relations"] == 176
    assert b["analyzed"] == 36
    assert b["deferred"] == 140
    assert b["truncated"] is True


def test_summary_empty_task():
    s = trace_repo.summary("no_such_task")
    assert s["total_duration_ms"] == 0
    assert s["stages"] == []
    assert s["budget"] == {}


def test_detail_none_handled():
    """没 detail 的记录不能让 summary 崩。"""
    trace_repo.add("t1", "generating_audio", "completed", 0)
    s = trace_repo.summary("t1")
    assert s["stages"][0]["detail"] is None


def test_truncated_flag_survives():
    """截断标记必须能传到 summary —— 这是解释「没证据」的关键。"""
    trace_repo.add("t1", "building_knowledge", "completed", 50,
                   {"relations": 176, "analyzed": 36, "deferred": 140, "truncated": True})
    b = trace_repo.summary("t1")["budget"]
    assert b["truncated"] is True
    assert b["analyzed"] + b["deferred"] == b["relations"]
