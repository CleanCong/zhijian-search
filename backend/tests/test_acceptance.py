"""M1 验收用例。

把真实联调时跑出来的三个场景固化成可重复的测试。
它们守的不是「功能能用」，而是**几个容易回归的语义**：

    1. 缓存命中 ≠ 没有分析记录
    2. 预算截断 ≠ 渠道失败
    3. warnings / notes 的分界
    4. 前端需要的字段一个都不能少

以后改 Planner / Cache / Trace 时，这几个用例会先叫。
"""

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from generation.providers import register, reset, set_active  # noqa: E402
from generation.providers import mock as mock_mod  # noqa: E402
from services import retrieval_service  # noqa: E402
from storage.database import reset_db  # noqa: E402

P = "/api/v1"


@pytest.fixture
def client(tmp_path, monkeypatch):
    reset_db()
    reset()
    register("mock", mock_mod.build, requires_credentials=False)
    set_active("mock")
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "mock")
    monkeypatch.setenv("PIPELINE_MODE", "mock")
    return TestClient(main.app)


def run_task(client, query="为什么飞机那么重，却能飞起来？", timeout=15.0):
    tid = client.post(f"{P}/generations", json={"query": query, "depth": "beginner"}).json()["data"]["task_id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"{P}/generations/{tid}").json()["data"]
        if s["status"] in ("completed", "failed", "partial_failed"):
            return tid, s
        time.sleep(0.05)
    raise AssertionError("任务超时")


# ---------------- 场景 1：缓存命中 ----------------

def test_cache_hit_marks_reused_not_missing(client):
    """第二次同问题：命中缓存，Trace 要标 cache_reused。

    不标的话，前端看到缺 analyzed 会显示「分析状态不可用」，
    而真相是「复用了一份早就分析好的包」。这两件事对用户意义完全不同。
    """
    q = "缓存命中专项测试问题"
    tid1, s1 = run_task(client, q)
    assert s1["status"] == "completed"

    tid2, s2 = run_task(client, q)
    assert s2["status"] == "completed"
    assert tid1 != tid2, "应该是两个任务，共用一份包"

    tr = client.get(f"{P}/generations/{tid2}/trace").json()["data"]
    stages = {x["stage"]: x for x in tr["stages"]}
    kb = stages["building_knowledge"]["detail"]

    assert kb.get("cache_reused") is True, "缓存命中必须显式标记"
    assert "复用" in (kb.get("note") or ""), "要说明是复用，不是分析失败"

    # 包的 ID 应该和第一次一致
    r1 = client.get(f"{P}/generations/{tid1}/result").json()["data"]
    r2 = client.get(f"{P}/generations/{tid2}/result").json()["data"]
    assert r1["package_id"] == r2["package_id"]


def test_cache_hit_still_returns_full_result(client):
    """命中缓存不能让结果变空 —— 包和脚本都得有。"""
    q = "缓存复用完整性测试"
    run_task(client, q)
    tid, s = run_task(client, q)

    r = client.get(f"{P}/generations/{tid}/result").json()["data"]
    assert r["package"] is not None
    assert r["script"] is not None
    assert len(r["package"]["claims"]) > 0
    assert len(r["script"]["scenes"]) > 0


# ---------------- 场景 2：预算截断 ----------------
#
# 不在端到端层测这个场景，原因：截断发生在 retrieve_evidences 内部，
# 而 mock 模式不调检索，real 模式要真打知乎（耗时且花额度）。
#
# 单元测试已覆盖语义（见 test_retrieval_service.py::test_budget_truncation）：
#   截断进 notes、errors 为空、budget_truncated 为 True
#
# 真实模式下的端到端表现已在 2026-12-02 联调中手工验证：
#   「天空为什么是蓝色」改前 partial_failed → 改后 completed

# ---------------- 场景 3：字段完整性 ----------------

def test_result_has_everything_frontend_needs(client):
    """前端渲染需要的字段一个都不能少。

    App.tsx 依赖：result.status / warnings / notes / package.claims /
    script.scenes[].{narration,start_ms,end_ms,audio_url}
    """
    tid, s = run_task(client)
    r = client.get(f"{P}/generations/{tid}/result").json()["data"]

    assert isinstance(r["status"], str)
    assert isinstance(r["warnings"], list)
    assert isinstance(r["notes"], list)

    pkg = r["package"]
    assert isinstance(pkg["claims"], list) and pkg["claims"]
    assert isinstance(pkg["evidence"], list) and pkg["evidence"]
    assert isinstance(pkg["controversies"], list)
    assert pkg.get("finalized") is True

    script = r["script"]
    assert isinstance(script["scenes"], list) and script["scenes"]
    sc = script["scenes"][0]
    for f in ("narration", "start_ms", "end_ms"):
        assert f in sc, f"Scene 缺 {f}"
    assert isinstance(sc["narration"], str) and sc["narration"]


def test_audio_url_playable(client):
    """音频不只是有 URL，要真能取到、支持 Range。"""
    tid, _ = run_task(client)
    r = client.get(f"{P}/generations/{tid}/result").json()["data"]
    url = r["script"]["scenes"][0].get("audio_url")
    assert url, "必须有音频 URL"

    assert client.get(url).status_code == 200
    r206 = client.get(url, headers={"Range": "bytes=0-99"})
    assert r206.status_code == 206
    assert r206.headers.get("content-range")


# ---------------- 场景 4：状态语义（回归守门）----------------

def test_completed_implies_empty_warnings(client):
    """completed 和 warnings 不能自相矛盾。"""
    for q in ("状态一致性测试甲", "状态一致性测试乙"):
        _, s = run_task(client, q)
        if s["status"] == "completed":
            assert s["warnings"] == [], f"{q}：completed 却带着 warnings"


def test_notes_do_not_affect_status(client):
    """只有 notes 没有 warnings 时，状态必须是 completed。"""
    tid, s = run_task(client, "notes 不影响状态测试")
    assert s["notes"], "这个场景应该有 notes"
    assert s["status"] == "completed", \
        f"notes={len(s['notes'])} 条不该影响状态，实际 {s['status']}"
