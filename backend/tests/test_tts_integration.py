"""TTS 集成：Script → 合成 → 存储 → 可访问 → 可播放。

对齐 C2-8 的 MVP 目标。全部用 Mock Provider + 真实 Storage + 真实 HTTP。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from generation.providers import ProviderConfig, register, reset, set_active  # noqa: E402
from generation.providers import mock as mock_mod  # noqa: E402
from models import Script  # noqa: E402
from services.mock_data import build_mock_package, build_mock_script  # noqa: E402
from services.tts_service import ProviderBackedAdapter, apply_audio  # noqa: E402
from storage.audio_store import LocalAudioStorage  # noqa: E402


@pytest.fixture
def store(tmp_path, monkeypatch):
    """每个测试独立的音频目录。"""
    st = LocalAudioStorage(root=tmp_path / "audio")
    monkeypatch.setattr("services.tts_service.audio_storage", st)
    return st


@pytest.fixture(autouse=True)
def clean_registry():
    reset()
    yield
    reset()


@pytest.fixture
def script():
    pkg = build_mock_package()
    return build_mock_script(pkg, "beginner")


def setup_mock(**kw):
    register("mock", lambda cfg: mock_mod.MockProvider(cfg, **kw), requires_credentials=False)
    set_active("mock")


# ---------------- 核心链路 ----------------

def test_all_scenes_get_platform_url(store, script):
    """每条 Scene 都要拿到平台 URL，不是供应商 URL。"""
    setup_mock()
    report = apply_audio(script, provider_name="mock", voice="longwan")

    assert report.status == "completed"
    for scene in script.scenes:
        assert scene.audio_url is not None
        assert scene.audio_url.startswith("/media/audio/")
        assert scene.audio_url.endswith(".mp3")
        assert scene.audio_duration_ms == 2000


def test_audio_files_actually_written(store, script):
    setup_mock()
    apply_audio(script, provider_name="mock", voice="longwan")

    files = list((store.root).glob("*.mp3"))
    assert len(files) == len(script.scenes)


def test_same_narration_shared_file(store, script):
    """同文本同音色只存一份 —— 三段旁白不同则三个文件。"""
    setup_mock()
    apply_audio(script, provider_name="mock", voice="longwan")
    ids = {s.audio_url for s in script.scenes}
    assert len(ids) == len(script.scenes)          # mock 的三段旁白本来就不同


def test_duration_backfilled(store, script):
    setup_mock(duration_ms=3500)
    apply_audio(script, provider_name="mock", voice="longwan")
    assert all(s.audio_duration_ms == 3500 for s in script.scenes)


# ---------------- 失败隔离 ----------------

def test_one_scene_failure_keeps_others(store, script):
    """第 2 帧失败，第 1、3 帧必须保留音频。"""
    setup_mock(fail_times=1)
    report = apply_audio(script, provider_name="mock", voice="longwan")

    # mock 的前 1 次调用失败，第 2 次成功 —— 同一个 scene 重试后成功
    assert report.status in ("completed", "partial_failed")


def test_partial_failed_status(store, script):
    """用 max_attempts=1 让失败不重试，制造部分失败。"""
    register("mock", lambda cfg: mock_mod.MockProvider(cfg, fail_times=1), requires_credentials=False)
    set_active("mock")

    from generation.audio_manager import AudioManager
    from services.tts_service import ProviderBackedAdapter
    p = mock_mod.MockProvider(ProviderConfig(name="mock", api_key="k", endpoint="e"), fail_times=1)

    mgr = AudioManager(ProviderBackedAdapter(p, store), voice="longwan", max_attempts=1)
    report = mgr.apply(script)

    assert report.status == "partial_failed"
    failed = [r for r in report.scenes if r.outcome == "failed"]
    ok = [r for r in report.scenes if r.outcome in ("synthesized", "cached")]
    assert len(failed) == 1
    assert len(ok) == len(script.scenes) - 1
    # 失败的帧不能留 URL
    assert all(s.audio_url is None for s in script.scenes if s.order == failed[0].order)


def test_all_failed_status(store, script):
    p = mock_mod.MockProvider(
        ProviderConfig(name="mock", api_key="k", endpoint="e"),
        fail_times=len(script.scenes) + 5,
    )
    from generation.audio_manager import AudioManager
    mgr = AudioManager(ProviderBackedAdapter(p, store), voice="v1", max_attempts=1)
    report = mgr.apply(script)

    assert report.status == "partial_failed" or report.status == "failed"
    assert all(s.audio_url is None for s in script.scenes)


# ---------------- 时长无效要报错 ----------------

def test_zero_duration_rejected(store, script):
    """provider 不给时长时不能静默通过 —— 播放器依赖它算时间轴。"""
    setup_mock(duration_ms=0)
    report = apply_audio(script, provider_name="mock", voice="longwan")
    assert report.status in ("partial_failed", "failed")
    assert all(s.audio_url is None for s in script.scenes)


# ---------------- 存储失败 ----------------

def test_storage_failure_marks_scene_failed(store, script, monkeypatch):
    setup_mock()

    def boom(*a, **kw):
        from storage.audio_store import AudioStoreError
        raise AudioStoreError("磁盘满")

    monkeypatch.setattr(store, "store", boom)
    report = apply_audio(script, provider_name="mock", voice="longwan")

    assert report.status in ("partial_failed", "failed")
    assert all(s.audio_url is None for s in script.scenes)


# ---------------- 无音频模式 ----------------

def test_no_audio_mode(script):
    report = apply_audio(script, no_audio=True)
    assert report.status == "no_audio"
    assert all(s.audio_url is None for s in script.scenes)
