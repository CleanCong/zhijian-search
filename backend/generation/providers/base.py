"""TTS 供应商抽象。

## 这一层解决什么

不同供应商在三件事上完全不同：

```
请求格式   阿里云用 JSON body + token，OpenAI 用 Bearer + 不同字段
认证方式   有的 token 有时效，有的长期 key
响应结构   有的返回 URL，有的返回二进制，有的要轮询任务
```

所以**适配器的接口不能预设任何一家的形状**。
这里只定义「输入什么、输出什么、怎么失败」，具体实现交给每个 provider。

## 为什么没有 parse_response

B 的 `tts_adapter.py` 里曾把 `parse_response` 作为注入点，
返回 `(audio_id, duration_ms)` —— 那个签名预设了「响应里一定有个 ID」。

换个供应商就没有 `audio_id` 了。

所以这一层改成：**provider 自己负责从头解析到尾**，
只对外承诺 `SynthesizedAudio`。中间的响应结构不外泄。

## 未配置时必须明确失败

不允许「没配供应商 → 返回空对象 → 上层以为成功了」。
没配就是 `ProviderNotConfiguredError`，调用方据此把任务标成失败。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from storage.audio_store import SynthesizedAudio


# ---------------- 错误分类 ----------------

class TTSError(Exception):
    """所有 TTS 相关错误的基类。"""

    retryable: bool = False

    def __init__(self, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(message)
        if retryable is not None:
            self.retryable = retryable


class ProviderNotConfiguredError(TTSError):
    """供应商没配好。不可重试 —— 重试一万次也还是没配。"""

    retryable = False


class TTSAuthError(TTSError):
    """认证失败（key 错、过期、权限不足）。不可重试，要人来修。"""

    retryable = False


class TTSRateLimitError(TTSError):
    """限流。可重试，但要有退避。"""

    retryable = True


class TTSTimeoutError(TTSError):
    """超时。可重试。"""

    retryable = True


class TTSProviderError(TTSError):
    """供应商侧错误（5xx、内部异常）。可重试。"""

    retryable = True


class TTSParseError(TTSError):
    """响应解析失败。多半是供应商改了格式，重试没用。"""

    retryable = False


# ---------------- 输入选项 ----------------

@dataclass
class TTSOptions:
    """合成参数。

    这些参数**会影响音频内容**，所以要参与 audio_id 计算。
    不同供应商支持的字段不同，不支持的忽略即可。
    """

    voice: str
    speed: float | None = None          # 0.5 ~ 2.0
    sample_rate: int | None = None      # 16000 / 24000 / 48000
    audio_format: str = "mp3"
    extra: dict = field(default_factory=dict)   # 供应商私有参数

    def cache_fingerprint(self) -> dict:
        """参与 audio_id 计算的字段。改这里等于改缓存键。"""
        return {
            "voice": self.voice,
            "speed": self.speed,
            "sample_rate": self.sample_rate,
            "format": self.audio_format,
        }


# ---------------- 供应商接口 ----------------

@runtime_checkable
class TTSProvider(Protocol):
    """一个可用的 TTS 供应商。

    实现者要保证：
        1. 成功时返回 SynthesizedAudio（bytes 或 source_url 至少一个）
        2. 失败时抛上面某个具体错误，不要抛裸 Exception
        3. 不打印、不记录任何凭证
    """

    name: str

    def synthesize(
        self,
        text: str,
        voice: str,
        options: TTSOptions | None = None,
    ) -> SynthesizedAudio:
        ...

    def is_configured(self) -> bool:
        """凭证和必要配置是否齐全。启动时允许 False，调用时才报错。"""
        ...
