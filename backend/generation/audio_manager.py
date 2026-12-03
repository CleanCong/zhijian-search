"""Audio Manager：按 Scene 分段合成，写回音频元数据，再重算时间轴。

守住六条：
    1. 一帧一次合成，不整段生成后猜时间点
    2. audio_url / audio_duration_ms 来自适配器，时长是真实音频时长
    3. 合成后只调 Script.recalc_timeline()，绝不改 Scene.order
    4. 无音频模式（adapter=None 或 no_audio=True）仍可播放，用旁白粗估时间
    5. 失败重试有上限；单帧失败不拖垮整份脚本，状态记进报告交 C 持久化
    6. TTS 缓存键 = hash(text + voice + format)，命中缓存不重复合成
"""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from generation.tts_adapter import (
    DEFAULT_FORMAT,
    DEFAULT_VOICE,
    AudioResult,
    TTSAdapter,
    tts_cache_key,
)
from models import Scene, Script

SceneAudioOutcome = Literal["synthesized", "cached", "skipped", "failed"]
AudioStatus = Literal["completed", "partial_failed", "no_audio"]


class SceneAudioRecord(BaseModel):
    """单帧合成结果，供 C 持久化到任务 Trace。"""

    model_config = ConfigDict(extra="forbid")

    scene_id: str
    order: int
    outcome: SceneAudioOutcome
    attempts: int = 0
    audio_id: str | None = None
    duration_ms: int | None = None
    error: str | None = None


class AudioReport(BaseModel):
    """整份脚本的音频生成报告。"""

    model_config = ConfigDict(extra="forbid")

    status: AudioStatus
    adapter: str
    voice: str
    succeeded: int = 0
    cached: int = 0
    skipped: int = 0
    failed: int = 0
    scenes: list[SceneAudioRecord] = Field(default_factory=list)
    total_duration_ms: int = 0


class AudioManager:
    """可注入的音频编排器。C 传入配置好的 Adapter 后调用 apply()。"""

    def __init__(
        self,
        adapter: TTSAdapter | None,
        *,
        voice: str = DEFAULT_VOICE,
        options: dict[str, Any] | None = None,
        fmt: str = DEFAULT_FORMAT,
        # 单帧最多尝试次数（含首次，不是「重试次数」）
        #
        # 为什么是 2 而不是 3：
        #   超时预算是 合成 60s + 下载 30s = 90s/次
        #   2 次 → 单帧最坏 180s
        #   3 次 → 单帧最坏 270s，5 帧串行就是 22.5 分钟
        #
        # 22 分钟才返回「音频生成失败」对用户没意义，不如早点失败。
        # 而且真失败了，多试一次也救不回来（供应商故障时三帧都失败）。
        max_attempts: int = 2,
        retry_delay_s: float = 0.0,
        cache: dict[str, AudioResult] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts 至少为 1（含首次尝试）")
        self.adapter = adapter
        self.voice = voice
        self.options = dict(options or {})
        self.fmt = fmt
        self.max_attempts = max_attempts
        self.retry_delay_s = max(0.0, retry_delay_s)
        self.cache = cache if cache is not None else {}

    def apply(self, script: Script, *, no_audio: bool = False) -> AudioReport:
        orders_before = [s.order for s in script.scenes]
        report = AudioReport(
            status="no_audio",
            adapter=self.adapter.name if self.adapter else "none",
            voice=self.voice,
        )

        # 无音频模式：清掉音频元数据，播放器靠 recalc_timeline 的旁白粗估继续工作。
        if no_audio or self.adapter is None:
            for scene in script.scenes:
                scene.audio_url = None
                scene.audio_duration_ms = None
                report.scenes.append(
                    SceneAudioRecord(
                        scene_id=scene.scene_id,
                        order=scene.order,
                        outcome="skipped",
                        error="无音频模式",
                    )
                )
                report.skipped += 1
            script.recalc_timeline()
            report.total_duration_ms = script.total_duration_ms
            self._assert_orders_unchanged(script, orders_before)
            return report

        for scene in script.scenes:
            record = self._synthesize_scene(scene)
            report.scenes.append(record)
            if record.outcome == "synthesized":
                report.succeeded += 1
            elif record.outcome == "cached":
                report.cached += 1
            elif record.outcome == "skipped":
                report.skipped += 1
            else:
                report.failed += 1

        # 真实时长写回后重算时间轴；recalc_timeline 不会改 order。
        script.recalc_timeline()
        report.total_duration_ms = script.total_duration_ms
        report.status = "partial_failed" if report.failed else "completed"
        self._assert_orders_unchanged(script, orders_before)
        return report

    def _synthesize_scene(self, scene: Scene) -> SceneAudioRecord:
        if not (scene.narration or "").strip():
            scene.audio_url = None
            scene.audio_duration_ms = None
            return SceneAudioRecord(
                scene_id=scene.scene_id, order=scene.order,
                outcome="skipped", error="空旁白",
            )

        key = tts_cache_key(scene.narration, self.voice, self.fmt)
        cached = self.cache.get(key)
        if cached is not None:
            return self._write_result(scene, cached, "cached", 0)

        last_error = "未知错误"
        attempts_done = 0
        for attempt in range(1, self.max_attempts + 1):
            attempts_done = attempt
            try:
                result = self.adapter.synthesize(  # type: ignore[union-attr]
                    scene.narration, self.voice, dict(self.options)
                )
            except Exception as exc:  # noqa: BLE001 —— 服务商异常统一收敛为报告
                last_error = f"{type(exc).__name__}: {exc}"
                retryable = getattr(exc, "retryable", True)
                if not retryable or attempt == self.max_attempts:
                    break
                if self.retry_delay_s:
                    time.sleep(self.retry_delay_s)
                continue

            if result.duration_ms <= 0:
                last_error = "音频时长无效"
                break
            self.cache[key] = result
            return self._write_result(scene, result, "synthesized", attempt)

        # 失败帧不保留可能失效的 URL，时间轴交给 recalc_timeline 用旁白粗估。
        scene.audio_url = None
        scene.audio_duration_ms = None
        return SceneAudioRecord(
            scene_id=scene.scene_id,
            order=scene.order,
            outcome="failed",
            attempts=attempts_done,
            error=last_error[:300],
        )

    @staticmethod
    def _write_result(
        scene: Scene, result: AudioResult, outcome: SceneAudioOutcome, attempts: int
    ) -> SceneAudioRecord:
        scene.audio_url = result.audio_url
        scene.audio_duration_ms = result.duration_ms
        return SceneAudioRecord(
            scene_id=scene.scene_id,
            order=scene.order,
            outcome=outcome,
            attempts=attempts,
            audio_id=result.audio_id,
            duration_ms=result.duration_ms,
        )

    @staticmethod
    def _assert_orders_unchanged(script: Script, before: list[int]) -> None:
        if [s.order for s in script.scenes] != before:
            raise RuntimeError("Audio Manager 不得修改 Scene.order")


def apply_audio(
    script: Script,
    adapter: TTSAdapter | None = None,
    *,
    no_audio: bool = False,
    **manager_options: Any,
) -> AudioReport:
    """C 集成用的便捷入口。adapter 未提供时进入无音频模式。"""
    return AudioManager(adapter, **manager_options).apply(script, no_audio=no_audio)
