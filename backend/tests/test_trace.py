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


# ---------------- 持久化失败不能污染任务状态 ----------------

def test_persist_failure_goes_to_notes_not_warnings(tmp_path, monkeypatch):
    """持久化失败是运维问题，不该让任务在业务上显示成 partial_failed。

    更关键的是它会形成恶性循环：
      持久化失败 → 加 warning → partial_failed → 下次还失败 → 再加一条
    """
    from services.task_service import TaskService
    from storage.repositories import task_repo

    def boom(*a, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(task_repo, "save", boom)

    svc = TaskService()
    t = svc.create("持久化失败测试", "beginner")
    svc.add_note(t.task_id, "正常提示")
    svc.complete(t.task_id, {})

    got = svc.get(t.task_id)
    assert got.status == "completed", "持久化失败不应把任务判成 partial_failed"
    assert got.warnings == [], "持久化失败不该进 warnings"
    assert any("持久化失败" in n for n in got.notes), "失败必须可见，不能静默"


def test_notes_persist_and_reload(tmp_path, monkeypatch):
    """notes 要真能落库并读回来 —— 之前表没这列，写一次失败一次。"""
    from services.task_service import TaskService
    from storage.repositories import task_repo

    svc = TaskService()
    t = svc.create("落库测试", "beginner")
    svc.add_note(t.task_id, "检索摘要 X 条")
    svc.complete(t.task_id, {})

    row = task_repo.get(t.task_id)          # 返回 dict
    assert row is not None
    assert any("检索摘要" in n for n in row["notes"])
    assert row["status"] == "completed"


# ---------------- 持久化失败不能污染任务状态 ----------------

def test_persist_failure_goes_to_notes_not_warnings(tmp_path, monkeypatch):
    """持久化失败是运维问题，不该让任务在业务上显示成 partial_failed。

    更关键的是它会形成恶性循环：
      持久化失败 → 加 warning → partial_failed → 下次还失败 → 再加一条
    """
    from services.task_service import TaskService
    from storage.repositories import task_repo

    def boom(*a, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(task_repo, "save", boom)

    svc = TaskService()
    t = svc.create("持久化失败测试", "beginner")
    svc.add_note(t.task_id, "正常提示")
    svc.complete(t.task_id, {})

    got = svc.get(t.task_id)
    assert got.status == "completed", "持久化失败不应把任务判成 partial_failed"
    assert got.warnings == [], "持久化失败不该进 warnings"
    assert any("持久化失败" in n for n in got.notes), "失败必须可见，不能静默"


def test_notes_persist_and_reload(tmp_path, monkeypatch):
    """notes 要真能落库并读回来 —— 之前表没这列，写一次失败一次。"""
    from services.task_service import TaskService
    from storage.repositories import task_repo

    svc = TaskService()
    t = svc.create("落库测试", "beginner")
    svc.add_note(t.task_id, "检索摘要 X 条")
    svc.complete(t.task_id, {})

    row = task_repo.get(t.task_id)          # 返回 dict
    assert row is not None
    assert any("检索摘要" in n for n in row["notes"])
    assert row["status"] == "completed"
