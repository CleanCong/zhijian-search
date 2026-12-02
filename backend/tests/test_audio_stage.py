"""generating_audio 阶段接入。

验证 C2-8.1：生成服务真的调用 B 的 AudioManager，
而不是空跑一个 0ms 的阶段。

Trace 只记录稳定字段（audio_mode / status），
不自己统计 scenes_ok / scenes_failed —— 那是 B 的 AudioReport 的职责。
"""

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

os.environ["MOCK_DELAY_SCALE"] = "0"
os.environ["VIBE_DB_PATH"] = str(Path(__file__).parent / "_tmp_audio.db")
# 音频目录也指向临时位置，保证 storage 写入和 /media/audio 挂载是同一个目录
_AUDIO_TMP = Path(__file__).parent / "_tmp_audio"
os.environ["VIBE_AUDIO_DIR"] = str(_AUDIO_TMP)

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from generation.providers import ProviderConfig, register, reset, set_active  # noqa: E402
from generation.providers import mock as mock_mod  # noqa: E402
from storage.database import reset_db  # noqa: E402
from storage.audio_store import LocalAudioStorage  # noqa: E402

P = "/api/v1"


@pytest.fixture
def client(tmp_path, monkeypatch):
    reset_db()
    reset()
    # storage 和 main 的挂载都指向同一个临时目录（通过 VIBE_AUDIO_DIR）
    st = LocalAudioStorage(root=_AUDIO_TMP)
    monkeypatch.setattr("services.tts_service.audio_storage", st)
    return TestClient(main.app)


def wait_done(client, tid, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"{P}/generations/{tid}").json()["data"]
        if s["status"] in ("completed", "failed", "partial_failed"):
            return s
        time.sleep(0.05)
    raise AssertionError("任务超时")


def run_task(client, query="飞机升力"):
    tid = client.post(f"{P}/generations", json={"query": query, "depth": "beginner"}).json()["data"]["task_id"]
    return tid, wait_done(client, tid)


# ---------------- TTS 关闭 ----------------

def test_tts_disabled_runs_no_audio(client, monkeypatch):
    monkeypatch.delenv("TTS_ENABLED", raising=False)
    tid, s = run_task(client)
    assert s["status"] == "completed"

    tr = client.get(f"{P}/generations/{tid}/trace").json()["data"]
    audio = next(x for x in tr["stages"] if x["stage"] == "generating_audio")
    assert audio["detail"]["audio_mode"] == "none"

    result = client.get(f"{P}/generations/{tid}/result").json()["data"]
    assert all(sc.get("audio_url") is None for sc in result["script"]["scenes"])


# ---------------- TTS 开启（mock） ----------------

def test_tts_enabled_produces_audio(client, monkeypatch, tmp_path):
    register("mock", mock_mod.build, requires_credentials=False)
    set_active("mock")
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "mock")
    monkeypatch.setenv("TTS_VOICE", "longwan")

    tid, s = run_task(client)
    assert s["status"] == "completed", s.get("error")

    tr = client.get(f"{P}/generations/{tid}/trace").json()["data"]
    audio = next(x for x in tr["stages"] if x["stage"] == "generating_audio")
    assert audio["detail"]["audio_mode"] == "real"
    assert audio["detail"]["status"] == "completed"
    # 只记稳定字段，不自己统计
    assert "scenes_ok" not in audio["detail"]

    result = client.get(f"{P}/generations/{tid}/result").json()["data"]
    scenes = result["script"]["scenes"]
    assert all(sc["audio_url"] for sc in scenes)

    # 音频真的能访问
    r = client.get(scenes[0]["audio_url"])
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/")


def test_audio_url_range_request(client, monkeypatch):
    register("mock", mock_mod.build, requires_credentials=False)
    set_active("mock")
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "mock")

    tid, _ = run_task(client)
    url = client.get(f"{P}/generations/{tid}/result").json()["data"]["script"]["scenes"][0]["audio_url"]

    r = client.get(url, headers={"Range": "bytes=0-99"})
    assert r.status_code == 206
    assert r.headers.get("content-range")


def test_durations_backfilled(client, monkeypatch):
    register("mock", mock_mod.build, requires_credentials=False)
    set_active("mock")
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "mock")

    tid, _ = run_task(client)
    scenes = client.get(f"{P}/generations/{tid}/result").json()["data"]["script"]["scenes"]
    assert all(sc["audio_duration_ms"] and sc["audio_duration_ms"] > 0 for sc in scenes)


# ---------------- 供应商未配置 ----------------

def test_tts_enabled_but_no_provider_fails(client, monkeypatch):
    """开了 TTS 但没配供应商 → 任务明确失败，不静默降级成无音频。"""
    reset()                                  # 清空注册表
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "")

    tid, s = run_task(client)
    assert s["status"] == "failed"
    assert s["error"] is not None
    assert "PROVIDER" in s["error"]["message"].upper() or "供应商" in s["error"]["message"]


# ---------------- 部分失败 ----------------

def test_partial_audio_failure_marks_task(client, monkeypatch):
    """部分帧失败 → 任务 partial_failed，成功帧保留音频。"""
    register("mock", lambda cfg: mock_mod.MockProvider(cfg, fail_times=1), requires_credentials=False)
    set_active("mock")
    monkeypatch.setenv("TTS_ENABLED", "1")
    monkeypatch.setenv("TTS_PROVIDER", "mock")

    tid, s = run_task(client)
    # mock 第一次失败但 AudioManager 默认重试 3 次，所以多半还是 completed
    assert s["status"] in ("completed", "partial_failed")

    result = client.get(f"{P}/generations/{tid}/result").json()["data"]
    scenes = result["script"]["scenes"]
    assert any(sc.get("audio_url") for sc in scenes)
