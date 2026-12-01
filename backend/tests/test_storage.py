"""持久化测试。

核心验收：重启后数据还在。
测试用临时数据库，不污染开发库。
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import KnowledgePackage, Script  # noqa: E402
from services.mock_data import build_mock_package, build_mock_script  # noqa: E402
from storage.database import get_conn, init_db, reset_db  # noqa: E402
from storage.repositories import package_repo, script_repo, task_repo  # noqa: E402


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """每个测试用独立的库文件。"""
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("VIBE_DB_PATH", str(db_file))
    init_db()
    yield db_file
    monkeypatch.delenv("VIBE_DB_PATH", raising=False)


# ---------------- 包 ----------------

def test_package_roundtrip_identical():
    """存进去和读出来必须完全一致（C2-4 验收项）。"""
    pkg = build_mock_package()
    package_repo.save(pkg)
    back = package_repo.get(pkg.package_id)
    assert back is not None
    assert json.dumps(pkg.model_dump(mode="json"), sort_keys=True) == \
           json.dumps(back.model_dump(mode="json"), sort_keys=True)


def test_package_nested_not_lost():
    pkg = build_mock_package()
    package_repo.save(pkg)
    back = package_repo.get(pkg.package_id)
    assert len(back.claims) == len(pkg.claims)
    assert len(back.evidence) == len(pkg.evidence)
    assert len(back.claim_evidences) == len(pkg.claim_evidences)
    assert len(back.controversies) == len(pkg.controversies)
    assert back.analogy is not None and back.analogy.title == pkg.analogy.title


def test_package_claim_status_survives():
    """证据状态是算出来的，存回来不能变。"""
    pkg = build_mock_package()
    before = {c.claim_id: c.evidence_status for c in pkg.claims}
    package_repo.save(pkg)
    back = package_repo.get(pkg.package_id)
    assert {c.claim_id: c.evidence_status for c in back.claims} == before


def test_package_missing_returns_none():
    assert package_repo.get("pkg_nope") is None


# ---------------- 脚本 ----------------

def test_script_roundtrip():
    pkg = build_mock_package()
    sc = build_mock_script(pkg, "beginner")
    script_repo.save(sc)
    back = script_repo.get(sc.script_id)
    assert back is not None
    assert [s.order for s in back.scenes] == [s.order for s in sc.scenes]
    assert back.total_duration_ms == sc.total_duration_ms


def test_script_by_pkg_depth():
    pkg = build_mock_package()
    for depth in ("beginner", "advanced", "professional"):
        script_repo.save(build_mock_script(pkg, depth))

    for depth in ("beginner", "advanced", "professional"):
        hit = script_repo.get_by_pkg_depth(pkg.package_id, depth)
        assert hit is not None, f"{depth} 档没命中"
        assert hit.depth == depth


def test_script_upsert_same_pkg_depth():
    """同一个包同一档存两次，应该覆盖而不是报错。"""
    pkg = build_mock_package()
    sc1 = build_mock_script(pkg, "beginner")
    script_repo.save(sc1)
    sc2 = build_mock_script(pkg, "beginner")
    script_repo.save(sc2)
    hit = script_repo.get_by_pkg_depth(pkg.package_id, "beginner")
    assert hit is not None


def test_script_missing_depth():
    pkg = build_mock_package()
    script_repo.save(build_mock_script(pkg, "beginner"))
    assert script_repo.get_by_pkg_depth(pkg.package_id, "professional") is None


# ---------------- 任务 ----------------

def test_task_persist_and_reload():
    """模拟重启：清掉内存，从库里读回来。"""
    from services.task_service import Task, TaskService

    task = Task(task_id="task_test", query="为什么飞机能飞", depth="beginner")
    task_repo.save(task)

    # 新的 service 实例 = 内存为空
    fresh = TaskService()
    loaded = fresh.get("task_test")
    assert loaded.query == "为什么飞机能飞"
    assert loaded.depth == "beginner"
    assert loaded.status == "queued"


def test_task_stages_persist():
    from services.task_service import Task

    task = Task(task_id="task_stages", query="q", depth="beginner")
    task.stages = [{"stage": "retrieving", "status": "completed", "duration_ms": 900}]
    task.status = "extracting"
    task.progress = 40
    task_repo.save(task)

    row = task_repo.get("task_stages")
    assert row["status"] == "extracting"
    assert row["progress"] == 40
    assert len(row["stages"]) == 1
    assert row["stages"][0]["duration_ms"] == 900


def test_task_update_fields():
    from services.task_service import Task

    task = Task(task_id="task_upd", query="q", depth="beginner")
    task_repo.save(task)
    task_repo.update_fields("task_upd", status="completed", progress=100, package_id="kp_1")

    row = task_repo.get("task_upd")
    assert row["status"] == "completed"
    assert row["progress"] == 100
    assert row["package_id"] == "kp_1"


def test_task_missing_returns_none():
    assert task_repo.get("task_nope") is None


# ---------------- 全链路：任务 → 包 → 脚本 都能恢复 ----------------

def test_full_chain_survives_restart():
    """一次生成的结果全部落库，新实例能完整读回。"""
    from services.task_service import Task, TaskService

    pkg = build_mock_package()
    sc = build_mock_script(pkg, "beginner")
    task = Task(task_id="task_chain", query=pkg.query, depth="beginner")
    task.status = "completed"
    task.progress = 100
    task.package_id = pkg.package_id
    task.script_id = sc.script_id

    package_repo.save(pkg)
    script_repo.save(sc)
    task_repo.save(task)

    # 模拟重启
    fresh = TaskService()
    t = fresh.get("task_chain")
    assert t.status == "completed"

    p = package_repo.get(t.package_id)
    s = script_repo.get(t.script_id)
    assert p is not None and s is not None
    assert s.package_id == p.package_id
    assert all(ev in {e.evidence_id for e in p.evidence}
               for ev in [x for sc_ in s.scenes for x in sc_.evidence_ids])
