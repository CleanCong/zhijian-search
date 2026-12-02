"""TTS 集成层（C2-8）。

## 分工

    B 的 AudioManager   逐 Scene 合成 · 失败隔离 · 缓存 · 时间轴重算
    C 的这层           Provider 选择 · 音频转存 · 稳定 URL

**不重写 AudioManager**。这里只做一件事：
把 C 的 Provider + Storage 包装成 B 能用的 Adapter，交给 AudioManager。

## 为什么需要 Adapter

B 的接口是 `synthesize(text, voice, options) -> AudioResult`，
其中 `AudioResult.audio_url` 必须是**平台自己的稳定 URL**。

C 的 Provider 返回 `SynthesizedAudio`（bytes 或供应商临时 URL），
还需要一步 `storage.store()` 才能变成平台 URL。

这个转换就是 Adapter 的全部职责。

## 异常约定

B 的 AudioManager 里有这一行：

    retryable = getattr(exc, "retryable", True)

所以 C 的 TTSError 子类**不用转换**，`retryable` 属性直接生效：
    TTSAuthError         → 不重试
    TTSRateLimitError    → 重试
    AudioStoreError      → 默认 True（磁盘抖动值得再试一次）
"""

from __future__ import annotations

from typing import Any

from generation.audio_manager import AudioManager, AudioReport
from generation.providers import (
    TTSOptions,
    TTSProvider,
    TTSProviderError,
    get_provider,
)
from generation.tts_adapter import AudioResult
from models import Script
from storage.audio_store import AudioStoreError, LocalAudioStorage, audio_storage


class ProviderBackedAdapter:
    """把 C 的 Provider + Storage 包装成 B 的 TTSAdapter。

    一次 `synthesize()` 走完三步：
        1. provider 产出音频（bytes 或临时 URL）
        2. storage 转存成平台文件
        3. 返回带稳定 URL 的 AudioResult
    """

    def __init__(
        self,
        provider: TTSProvider,
        storage: LocalAudioStorage | None = None,
        *,
        model: str = "",
        sample_rate: int | None = None,
    ) -> None:
        self._provider = provider
        self._storage = storage or audio_storage
        self._model = model
        self._sample_rate = sample_rate
        self.name = getattr(provider, "name", "provider")

    def synthesize(self, text: str, voice: str, options: dict[str, Any]) -> AudioResult:
        opts = TTSOptions(
            voice=voice,
            speed=options.get("speed"),
            sample_rate=options.get("sample_rate", self._sample_rate),
            audio_format=options.get("format", "mp3"),
            extra=options,
        )

        # ① 供应商合成
        audio = self._provider.synthesize(text, voice, opts)

        # ② 转存成平台文件（这一步失败会抛 AudioStoreError，交给 AudioManager 判 retryable）
        stored = self._storage.store(
            audio,
            text=text,
            voice=voice,
            model=self._model,
            speed=opts.speed,
            sample_rate=opts.sample_rate,
        )

        # ③ 时长必须 > 0，否则 AudioManager 会判「音频时长无效」
        duration = stored.duration_ms if stored.duration_ms and stored.duration_ms > 0 else 0
        if duration <= 0:
            raise TTSProviderError(
                f"{self.name} 未返回有效时长，且平台无法从音频推导，"
                f"该帧不能用于播放",
                retryable=False,
            )

        return AudioResult(
            audio_url=stored.audio_url,
            duration_ms=duration,
            format=stored.audio_format,
            audio_id=stored.audio_id,
        )


def build_audio_manager(
    *,
    provider_name: str | None = None,
    voice: str = "",
    options: dict[str, Any] | None = None,
    storage: LocalAudioStorage | None = None,
    max_attempts: int = 3,
) -> AudioManager:
    """组装一个可用的 AudioManager。

    供应商从 registry 取。没配好会抛 ProviderNotConfiguredError ——
    调用方（生成服务）据此把任务标成 failed，而不是静默跳过音频。
    """
    provider = get_provider() if provider_name is None else _provider_by_name(provider_name)
    adapter = ProviderBackedAdapter(provider, storage)
    return AudioManager(
        adapter,
        voice=voice or _default_voice(provider),
        options=options or {},
        max_attempts=max_attempts,
    )


def apply_audio(
    script: Script,
    *,
    provider_name: str | None = None,
    voice: str = "",
    no_audio: bool = False,
    storage: LocalAudioStorage | None = None,
) -> AudioReport:
    """给 Script 补音频。高层入口，生成服务直接调这个。"""
    if no_audio:
        from generation.audio_manager import AudioManager as _AM
        return _AM(None, voice=voice or "none").apply(script, no_audio=True)

    manager = build_audio_manager(provider_name=provider_name, voice=voice, storage=storage)
    return manager.apply(script)


def _provider_by_name(name: str) -> TTSProvider:
    from generation.providers import registry

    registry.set_active(name)
    return get_provider()


def _default_voice(provider: TTSProvider) -> str:
    return getattr(provider, "default_voice", "") or "default"


__all__ = ["ProviderBackedAdapter", "build_audio_manager", "apply_audio"]
