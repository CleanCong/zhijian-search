"""Audio Manager：按帧合成、真实时长、重算时间轴、重试与无音频降级。"""
from __future__ import annotations

import pytest

from generation.audio_manager import AudioManager, apply_audio
from generation.tts_adapter import (
    DEFAULT_FORMAT,
    AudioResult,
    TTSError,
    estimated_duration_ms,
    tts_cache_key,
)
from models import Scene, Script


class ScriptedAdapter:
    """测试用适配器：按旁白返回固定时长，可注入失败次数。"""

    name = "scripted"

    def __init__(self, durations: dict[str, int], failures: dict[str, int] | None = None,
                 non_retryable: set[str] | None = None):
        self.durations = durations
        self.failures = dict(failures or {})
        self.non_retryable = non_retryable or set()
        self.calls: list[str] = []

    def synthesize(self, text, voice, options):
        self.calls.append(text)
        if self.failures.get(text, 0) > 0:
            self.failures[text] -= 1
            raise TTSError("服务商抖动", retryable=text not in self.non_retryable)
        key = tts_cache_key(text, voice, DEFAULT_FORMAT)
        return AudioResult(
            audio_url=f"/media/audio/tts_{key}",
            duration_ms=self.durations[text],
            format=DEFAULT_FORMAT,
            audio_id=f"tts_{key}",
        )


def _script(texts: list[str]) -> Script:
    return Script(
        script_id="sc_audio",
        package_id="kp_audio",
        depth="beginner",
        scenes=[
            Scene(scene_id=f"s{i}", order=i, narration=text, subtitle=text)
            for i, text in enumerate(texts)
        ],
    )


def test_segmented_synthesis_uses_real_duration_and_recalculates_timeline():
    script = _script(["第一段旁白", "第二段旁白", "第三段旁白"])
    adapter = ScriptedAdapter({"第一段旁白": 3200, "第二段旁白": 1500, "第三段旁白": 4700})

    report = AudioManager(adapter).apply(script)

    assert [s.order for s in script.scenes] == [0, 1, 2]
    assert [s.audio_duration_ms for s in script.scenes] == [3200, 1500, 4700]
    assert all(s.audio_url and s.audio_url.startswith("/media/audio/") for s in script.scenes)
    assert [(s.start_ms, s.end_ms) for s in script.scenes] == [
        (0, 3200), (3200, 4700), (4700, 9400),
    ]
    assert script.total_duration_ms == 9400
    assert len(adapter.calls) == 3  # 一帧一次，不整段合成
    assert report.status == "completed"
    assert report.succeeded == 3 and report.failed == 0
    assert report.total_duration_ms == 9400


def test_no_audio_mode_skips_adapter_and_stays_playable():
    script = _script(["无音频旁白一", "无音频旁白二"])
    adapter = ScriptedAdapter({"无音频旁白一": 3000, "无音频旁白二": 3000})

    report = AudioManager(adapter).apply(script, no_audio=True)

    assert adapter.calls == []
    assert all(s.audio_url is None for s in script.scenes)
    assert all(s.audio_duration_ms is None for s in script.scenes)
    assert script.total_duration_ms > 0  # 仍按旁白粗估，播放器可用
    assert report.status == "no_audio" and report.skipped == 2
    assert [s.order for s in script.scenes] == [0, 1]


def test_missing_adapter_enters_no_audio_mode():
    script = _script(["只有旁白"])
    report = apply_audio(script)  # C 未配置 Adapter 时不得报错
    assert report.status == "no_audio"
    assert script.total_duration_ms == estimated_duration_ms("只有旁白")


def test_retry_recovers_from_transient_failure():
    script = _script(["稳定帧", "抖动帧"])
    adapter = ScriptedAdapter(
        {"稳定帧": 2000, "抖动帧": 2500}, failures={"抖动帧": 1},
    )

    report = AudioManager(adapter, max_attempts=3).apply(script)

    assert report.status == "completed"
    assert report.scenes[1].outcome == "synthesized"
    assert report.scenes[1].attempts == 2
    assert script.scenes[1].audio_duration_ms == 2500
    assert adapter.calls.count("抖动帧") == 2


def test_non_retryable_failure_stops_immediately():
    script = _script(["不可重试"])
    adapter = ScriptedAdapter(
        {"不可重试": 2000}, failures={"不可重试": 1}, non_retryable={"不可重试"},
    )

    report = AudioManager(adapter, max_attempts=3).apply(script)

    assert report.failed == 1
    assert report.status == "partial_failed"
    assert report.scenes[0].attempts == 1
    assert adapter.calls.count("不可重试") == 1


def test_single_scene_failure_does_not_break_other_scenes():
    script = _script(["正常一", "失败帧", "正常二"])
    adapter = ScriptedAdapter(
        {"正常一": 3000, "失败帧": 2000, "正常二": 4000},
        failures={"失败帧": 99},
    )

    report = AudioManager(adapter, max_attempts=1).apply(script)

    assert report.status == "partial_failed"
    assert report.succeeded == 2 and report.failed == 1
    failed = script.scenes[1]
    assert failed.audio_url is None and failed.audio_duration_ms is None
    assert script.scenes[0].audio_duration_ms == 3000
    assert script.scenes[2].audio_duration_ms == 4000
    assert script.scenes[2].start_ms == 3000 + estimated_duration_ms("失败帧")
    assert script.scenes[2].end_ms == script.total_duration_ms


def test_cache_hit_does_not_call_adapter_again():
    script = _script(["缓存帧"])
    adapter = ScriptedAdapter({"缓存帧": 2600})
    manager = AudioManager(adapter)

    first = manager.apply(script)
    second = manager.apply(script)

    assert first.succeeded == 1
    assert second.cached == 1 and second.succeeded == 0
    assert adapter.calls == ["缓存帧"]
    assert script.scenes[0].audio_duration_ms == 2600


def test_empty_narration_is_skipped():
    script = _script(["有旁白", ""])
    adapter = ScriptedAdapter({"有旁白": 2100})

    report = AudioManager(adapter).apply(script)

    assert report.skipped == 1
    assert adapter.calls == ["有旁白"]
    assert script.scenes[1].audio_url is None
    assert script.total_duration_ms >= 2100


def test_reapplying_with_same_durations_is_idempotent():
    texts = ["幂等一", "幂等二"]
    durations = {"幂等一": 3300, "幂等二": 1700}

    first = _script(texts)
    second = _script(texts)
    AudioManager(ScriptedAdapter(durations)).apply(first)
    AudioManager(ScriptedAdapter(durations)).apply(second)

    assert [(s.start_ms, s.end_ms) for s in first.scenes] == [
        (s.start_ms, s.end_ms) for s in second.scenes
    ]
    assert first.total_duration_ms == second.total_duration_ms == 5000


def test_invalid_max_attempts_rejected():
    with pytest.raises(ValueError, match="max_attempts"):
        AudioManager(None, max_attempts=0)
