"""TTS 适配层：只定义调用逻辑，不持有凭证、不写文件、不拼本地路径。

责任边界（三方契约第六节）：
    B —— Adapter 接口、请求参数、分段策略、重试策略、AudioResult 字段定义
    C —— AccessKey／服务配置、传输实现、音频存储、audio_url 生成

因此本模块刻意做了四处依赖注入：
    1. token_provider：每次调用时由 C 取凭证，B 不保存、不打印、不进 Git
    2. transport：由 C 提供 HTTP 实现，B 只负责组装参数
    3. parse_response：服务商返回结构由 C 解析（本仓库没有真实返回样例，不猜）
    4. url_resolver：audio_id → audio_url 由 C 决定，B 不拼 `/media/audio/...`

Mock 适配器只用于本地与 Mock HTTP 测试，不进生产链路。
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

DEFAULT_VOICE = "cosyvoice-v3-flash:longwan"
DEFAULT_FORMAT = "mp3"

# C 注入的接口类型
TokenProvider = Any  # Callable[[], str]，用 Any 避免 3.10 下 Callable 泛型嵌套过深
UrlResolver = Any  # Callable[[str], str]
Transport = Any  # Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]
ResponseParser = Any  # Callable[[dict[str, Any]], tuple[str, int]] -> (audio_id, duration_ms)


class AudioResult(BaseModel):
    """契约 B-3：{ audio_url, duration_ms, format }。

    额外两个字段是 B 的追踪信息，C 可以忽略：
    - audio_id：缓存与去重用的服务端标识
    - cached：是否来自缓存（不是本次真实合成）
    """

    model_config = ConfigDict(extra="forbid")

    audio_url: str | None = None
    duration_ms: int = 0
    format: str = DEFAULT_FORMAT
    audio_id: str | None = None
    cached: bool = False


class TTSError(RuntimeError):
    """TTS 调用失败。retryable 决定 AudioManager 是否再试。"""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


@runtime_checkable
class TTSAdapter(Protocol):
    """服务商适配器契约。换服务商只需换实现，Audio Manager 不改。"""

    name: str

    def synthesize(self, text: str, voice: str, options: dict[str, Any]) -> AudioResult: ...


def tts_cache_key(text: str, voice: str, fmt: str = DEFAULT_FORMAT) -> str:
    """TTS 缓存键：hash(narration_text + voice + format)（契约第零节问题 4）。"""
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    raw = f"{normalized}\n{voice or ''}\n{fmt or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def estimated_duration_ms(text: str, *, chars_per_second: float = 4.5) -> int:
    """无音频时的兜底粗估，与 Script.recalc_timeline() 同口径。"""
    count = len(re.sub(r"\s+", "", text or ""))
    # 与 Script.recalc_timeline() 完全一致的下限，避免报告与真实时间轴对不上。
    return max(2000, int(count / chars_per_second * 1000))


class MockTTSAdapter:
    """确定性 Mock：不发网络、不写文件、不保存凭证。仅测试与 Mock 联调可用。"""

    name = "mock"

    def __init__(
        self,
        *,
        url_resolver: UrlResolver | None = None,
        fmt: str = DEFAULT_FORMAT,
        fail_times: int = 0,
    ) -> None:
        self._url_resolver = url_resolver
        self._fmt = fmt
        self._fail_times = max(0, fail_times)
        self.calls = 0

    def synthesize(self, text: str, voice: str, options: dict[str, Any]) -> AudioResult:
        self.calls += 1
        if not (text or "").strip():
            raise TTSError("空旁白不可合成", retryable=False)
        if self._fail_times > 0:
            self._fail_times -= 1
            raise TTSError("Mock 合成失败（模拟服务商抖动）", retryable=True)

        key = tts_cache_key(text, voice, self._fmt)
        audio_id = f"tts_{key}"
        # URL 必须由 C 注入的解析器给出；没注入就明确返回 None，不自行拼路径。
        url = self._url_resolver(audio_id) if self._url_resolver else None
        override = (options or {}).get("duration_ms")
        duration = int(override) if override else estimated_duration_ms(text)
        return AudioResult(
            audio_url=url,
            duration_ms=duration,
            format=self._fmt,
            audio_id=audio_id,
        )


class HttpTTSAdapter:
    """服务商调用骨架。B 负责参数与分段，C 注入运行条件。

    ``parse_response`` 必须返回 ``(audio_id, duration_ms)``。本仓库没有真实接口
    返回样例，所以不在这里猜测服务商字段结构——由 C 按实际文档提供解析器。
    """

    name = "http"

    def __init__(
        self,
        *,
        provider_name: str,
        endpoint: str,
        token_provider: TokenProvider,
        transport: Transport,
        parse_response: ResponseParser,
        url_resolver: UrlResolver,
        fmt: str = DEFAULT_FORMAT,
        timeout_s: int = 30,
    ) -> None:
        missing = [
            field
            for field, value in (
                ("provider_name", provider_name),
                ("endpoint", endpoint),
                ("token_provider", token_provider),
                ("transport", transport),
                ("parse_response", parse_response),
                ("url_resolver", url_resolver),
            )
            if not value
        ]
        if missing:
            raise ValueError(f"HttpTTSAdapter 缺少 C 注入项：{', '.join(missing)}")
        self._provider = provider_name
        self._endpoint = endpoint
        self._token_provider = token_provider
        self._transport = transport
        self._parse_response = parse_response
        self._url_resolver = url_resolver
        self._fmt = fmt
        self._timeout_s = timeout_s

    def synthesize(self, text: str, voice: str, options: dict[str, Any]) -> AudioResult:
        if not (text or "").strip():
            raise TTSError("空旁白不可合成", retryable=False)
        extra = dict(options or {})
        extra.pop("duration_ms", None)  # 该字段只给 Mock 用，不发给服务商
        payload = {
            "model": self._provider,
            "input": {"text": text},
            "voice": voice,
            "format": self._fmt,
            **extra,
        }
        headers = {
            "Authorization": f"Bearer {self._token_provider()}",
            "Content-Type": "application/json",
        }
        try:
            response = self._transport(self._endpoint, headers, payload)
            audio_id, duration_ms = self._parse_response(response)
        except TTSError:
            raise
        except Exception as exc:  # noqa: BLE001 —— 传输/解析异常统一交给重试策略
            raise TTSError(f"TTS 调用失败：{type(exc).__name__}: {exc}") from exc

        if not audio_id or int(duration_ms or 0) <= 0:
            raise TTSError("TTS 返回缺少 audio_id 或有效时长", retryable=False)
        return AudioResult(
            audio_url=self._url_resolver(str(audio_id)),
            duration_ms=int(duration_ms),
            format=self._fmt,
            audio_id=str(audio_id),
        )
