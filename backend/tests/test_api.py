"""API 层测试。

用 TestClient 直接打完整链路，不启动服务器。
Mock 延迟通过 MOCK_DELAY_SCALE=0 关闭，否则每个用例要等 4 秒。
"""

import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

# 必须在 import main 之前设置
os.environ["MOCK_DELAY_SCALE"] = "0"
# 用临时库，避免污染开发库 backend/_data/app.db
os.environ["VIBE_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "api_test.db")

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from services import store  # noqa: E402
from services.task_service import task_service  # noqa: E402

P = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean():
    task_service.clear()
    store.clear()
    yield
    task_service.clear()
    store.clear()


def wait_done(client, task_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = client.get(f"{P}/generations/{task_id}").json()["data"]
        if s["status"] in ("completed", "failed", "partial_failed", "cancelled"):
            return s
        time.sleep(0.05)
    raise AssertionError(f"任务超时未完成，最后状态 {s['status']}")


# ---------------- 基础 ----------------

def test_health(client):
    d = client.get(f"{P}/health").json()
    assert d["success"] is True
    assert d["data"]["status"] == "ok"
    assert d["data"]["schema_version"] == "1.0"


def test_request_id_in_body_and_header(client):
    r = client.get(f"{P}/health")
    rid = r.json()["request_id"]
    assert rid.startswith("req_")
    assert r.headers["X-Request-Id"] == rid


def test_openapi_available(client):
    spec = client.get("/openapi.json").json()
    assert f"{P}/generations" in spec["paths"]
    assert len(spec["paths"]) >= 8


# ---------------- 统一错误格式 ----------------

def test_404_unified(client):
    d = client.get(f"{P}/nope").json()
    assert d["success"] is False
    assert d["error"]["code"] == "NOT_FOUND"
    assert d["request_id"]


def test_validation_error_unified(client):
    d = client.post(f"{P}/generations", json={"query": ""}).json()
    assert d["success"] is False
    assert d["error"]["code"] == "VALIDATION_ERROR"


def test_invalid_depth_rejected(client):
    d = client.post(f"{P}/generations", json={"query": "x", "depth": "hacker"}).json()
    assert d["error"]["code"] == "VALIDATION_ERROR"


def test_task_not_found(client):
    d = client.get(f"{P}/generations/task_nope").json()
    assert d["error"]["code"] == "TASK_NOT_FOUND"


# ---------------- 完整链路 ----------------

def test_full_generation_flow(client):
    r = client.post(f"{P}/generations", json={"query": "为什么飞机能飞", "depth": "beginner"})
    assert r.status_code == 202
    body = r.json()["data"]
    assert body["status"] == "queued"
    tid = body["task_id"]

    s = wait_done(client, tid)
    assert s["status"] == "completed"
    assert s["progress"] == 100
    assert len(s["stages"]) == 5
    assert all(st["status"] == "completed" for st in s["stages"])

    res = client.get(f"{P}/generations/{tid}/result").json()["data"]
    pkg, script = res["package"], res["script"]
    assert len(pkg["claims"]) == 4
    assert len(pkg["evidence"]) == 4
    assert len(pkg["controversies"]) == 1
    assert len(pkg["glossary"]) == 3
    assert pkg["schema_version"] == "1.0"
    scenes = script["scenes"]
    assert len(scenes) >= 3, "真实生成器至少应给出开场/主张/争议帧"
    assert [x["order"] for x in scenes] == list(range(len(scenes)))
    assert script["meta"]["generator"] in ("template", "fallback")


def test_result_before_ready_returns_409_semantics(client):
    tid = client.post(f"{P}/generations", json={"query": "x", "depth": "beginner"}).json()["data"]["task_id"]
    d = client.get(f"{P}/generations/{tid}/result").json()
    # Mock 很快，可能已经完成；只在未完成时断言
    if d["success"] is False:
        assert d["error"]["code"] == "TASK_NOT_READY"


def test_claim_status_distribution(client):
    tid = client.post(f"{P}/generations", json={"query": "飞机升力", "depth": "beginner"}).json()["data"]["task_id"]
    wait_done(client, tid)
    pkg = client.get(f"{P}/generations/{tid}/result").json()["data"]["package"]
    statuses = {c["claim_id"]: c["evidence_status"] for c in pkg["claims"]}
    displays = {c["claim_id"]: c["display_confidence"] for c in pkg["claims"]}
    assert statuses["cl_003"] == "disputed"
    assert displays["cl_003"] == "low"          # disputed 一律 low


# ---------------- 切深度 ----------------

def test_switch_depth_reuses_package(client):
    tid = client.post(f"{P}/generations", json={"query": "飞机升力", "depth": "beginner"}).json()["data"]["task_id"]
    wait_done(client, tid)
    base = client.get(f"{P}/generations/{tid}/result").json()["data"]

    r = client.post(f"{P}/generations/{tid}/script", json={"depth": "professional"}).json()["data"]
    assert r["depth"] == "professional"
    assert r["package_id"] == base["package_id"]     # 知识包没换
    assert r["cached"] is False
    assert len(r["scenes"]) > len(base["script"]["scenes"]), "专业档应比入门档帧数更多"

    # 再切一次同档，应命中缓存
    r2 = client.post(f"{P}/generations/{tid}/script", json={"depth": "professional"}).json()["data"]
    assert r2["cached"] is True
    assert r2["script_id"] == r["script_id"]


def test_three_depths_have_different_content(client):
    tid = client.post(f"{P}/generations", json={"query": "飞机升力", "depth": "beginner"}).json()["data"]["task_id"]
    wait_done(client, tid)
    texts = {}
    for depth in ["beginner", "advanced", "professional"]:
        d = client.post(f"{P}/generations/{tid}/script", json={"depth": depth}).json()["data"]
        texts[depth] = d["scenes"][0]["narration"]
    assert len(set(texts.values())) == 3, "三档旁白不应相同"


# ---------------- 取消 ----------------

def test_cancel(client):
    """MOCK_DELAY_SCALE=0 时任务瞬间完成，所以两种结果都算正确：
    要么取消成功，要么提示「已结束无法取消」。"""
    tid = client.post(f"{P}/generations", json={"query": "取消测试", "depth": "beginner"}).json()["data"]["task_id"]
    r = client.delete(f"{P}/generations/{tid}").json()
    if r["success"]:
        assert r["data"]["status"] == "cancelled"
    else:
        assert r["error"]["code"] == "TASK_CANCELLED"
    s = client.get(f"{P}/generations/{tid}").json()["data"]
    assert s["status"] in ("cancelled", "completed", "partial_failed")


def test_cancel_nonexistent(client):
    d = client.delete(f"{P}/generations/task_nope").json()
    assert d["error"]["code"] == "TASK_NOT_FOUND"


# ---------------- 知识包接口 ----------------

def test_package_endpoint(client):
    tid = client.post(f"{P}/generations", json={"query": "飞机升力", "depth": "beginner"}).json()["data"]["task_id"]
    wait_done(client, tid)
    pid = client.get(f"{P}/generations/{tid}/result").json()["data"]["package_id"]

    pkg = client.get(f"{P}/packages/{pid}").json()["data"]
    assert pkg["package_id"] == pid
    assert len(pkg["claims"]) == 4

    rel = client.get(f"{P}/packages/{pid}/related").json()["data"]
    assert len(rel["items"]) == 2
    assert {x["source"] for x in rel["items"]} == {"llm", "zhihu_discovery"}


def test_package_not_found(client):
    d = client.get(f"{P}/packages/pkg_nope").json()
    assert d["error"]["code"] == "TASK_NOT_FOUND"


def test_ask_grounds_in_package_and_refuses_off_topic(client):
    """包内问题给依据，包外问题诚实说 unknown。

    A 的检索接入后，这条链路才真正可验：
    同一份包，问包内的事要判出 evidence 并带包内 ID，
    问不相干的事必须退回 unknown —— 两种情况在同一个接口上各自成立，
    才说明 grounding 是按材料判的，不是按问题像不像术语猜的。
    """
    tid = client.post(f"{P}/generations", json={"query": "飞机升力", "depth": "beginner"}).json()["data"]["task_id"]
    wait_done(client, tid)
    pid = client.get(f"{P}/generations/{tid}/result").json()["data"]["package_id"]

    inside = client.post(f"{P}/packages/{pid}/questions",
                         json={"question": "飞机为什么能飞起来"}).json()["data"]
    assert inside["placeholder"] is False
    assert isinstance(inside["answer"], str) and inside["answer"]
    assert inside["grounding"] == "evidence"
    assert inside["evidence_ids"], "判成 evidence 就必须给出证据 ID"
    assert inside["claim_ids"]

    outside = client.post(f"{P}/packages/{pid}/questions",
                          json={"question": "腌制泡菜要放多少盐"}).json()["data"]
    assert outside["grounding"] == "unknown"
    assert outside["evidence_ids"] == []
    assert outside["claim_ids"] == []


# ---------------- 回归：warnings 不能在收尾时被抹掉 ----------------

def test_retrieval_warning_survives_completion(client):
    """检索阶段写了 warning，任务收尾时必须还是 partial_failed。

    曾经 complete() 用 `task.warnings = warnings or []`，
    把前面 set_fields 写的 warning 清空，任务显示 completed。
    前端据此如实展示的能力就没了。
    """
    from services.task_service import task_service

    t = task_service.create("测试问题", "beginner")
    task_service.set_fields(t.task_id, warnings=["检索有渠道失败：global 502"])
    task_service.complete(t.task_id, {"package_id": "kp_x", "script_id": "sc_x"})

    got = task_service.get(t.task_id)
    assert got.status == "partial_failed"
    assert any("global 502" in w for w in got.warnings)


def test_audio_partial_failure_survives_completion(client):
    """音频部分失败的 warning 也要留住，且成功帧的音频不能丢。"""
    from services.task_service import task_service

    t = task_service.create("音频测试", "beginner")
    task_service.set_fields(t.task_id, warnings=["音频生成 partial_failed，部分帧无音频"])
    task_service.complete(t.task_id, {"package_id": "kp_y", "script_id": "sc_y"})

    got = task_service.get(t.task_id)
    assert got.status == "partial_failed"
    assert any("音频" in w for w in got.warnings)


def test_no_warning_still_completed(client):
    """没有 warning 时不能被误判成 partial_failed。"""
    from services.task_service import task_service

    t = task_service.create("干净任务", "beginner")
    task_service.complete(t.task_id, {"package_id": "kp_z", "script_id": "sc_z"})

    got = task_service.get(t.task_id)
    assert got.status == "completed"
    assert got.warnings == []


def test_explicit_empty_warnings_clears(client):
    """显式传 [] 表示明确清空 —— 语义要与「不传」区分开。"""
    from services.task_service import task_service

    t = task_service.create("清空测试", "beginner")
    task_service.set_fields(t.task_id, warnings=["临时警告"])
    task_service.complete(t.task_id, {}, warnings=[])

    got = task_service.get(t.task_id)
    assert got.status == "completed"
    assert got.warnings == []
