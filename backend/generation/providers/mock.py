"""Mock 供应商。

用途：
    1. 本地开发和测试（不花额度、不依赖网络）
    2. 验证「文本 → 合成结果 → 音频存储」整条链路

**不进生产链路** —— 它返回的是伪造音频字节，
真实播放时听起来是噪音。生产必须配真实供应商。
"""

from __future__ import annotations

from storage.audio_store import SynthesizedAudio

from generation.providers.base import TTSError, TTSOptions

# 一段极小的合法 MP3 头 + 静音数据，够让播放器识别格式
_FAKE_MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + b"\x00" * 400


class MockProvider:
    """返回固定字节的假供应商。"""

    name = "mock"

    def __init__(self, config=None, *, fail_times: int = 0, duration_ms: int = 2000) -> None:
        self.config = config
        self.fail_times = max(0, fail_times)     # 前 N 次故意失败，测试重试
        self.duration_ms = duration_ms
        self.calls = 0

    def is_configured(self) -> bool:
        return True                              # 不需要任何凭证

    def synthesize(
        self,
        text: str,
        voice: str,
        options: TTSOptions | None = None,
    ) -> SynthesizedAudio:
        self.calls += 1

        if not (text or "").strip():
            raise TTSError("空文本不可合成", retryable=False)

        if self.fail_times > 0:
            self.fail_times -= 1
            raise TTSError("Mock 合成失败（模拟供应商抖动）", retryable=True)

        opts = options or TTSOptions(voice=voice)
        return SynthesizedAudio(
            audio_bytes=_FAKE_MP3,
            audio_format=opts.audio_format,
            duration_ms=self.duration_ms,
            provider=self.name,
            provider_audio_id=None,          # 假供应商没有真实 ID
        )


def build(config) -> MockProvider:
    """注册用的工厂函数。

    注册时传 `requires_credentials=False` —— mock 不需要 key，
    否则本地开发和测试都得先配一堆假环境变量。
    """
    return MockProvider(config)
