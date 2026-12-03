"""阿里云百炼 CosyVoice 供应商。

## 用到的两个接口

```
创建音色（一次性配置，不在生成流程里）
  POST /api/v1/services/audio/tts/customization
  → voice_id

合成（每次任务调）
  POST /api/v1/services/audio/tts/SpeechSynthesizer
  → output.audio.url
```

## 三个必须记住的坑

**① format 在 input 里，不在顶层**

```
{"model": ..., "input": {"text": ..., "voice": ..., "format": "mp3"}}
                                       ↑ 这里
```

放顶层会被静默忽略，永远返回 WAV，体积大 2.4 倍。
这个坑实测踩过：顶层 format 返回 248KB WAV，input.format 返回 104KB MP3。

**② 返回的是临时 URL，必须立刻下载**

```
output.audio.url 带 OSS 签名 + expires_at
```

过一段时间就失效。不能把 URL 给前端，也不能存起来下次用。

**③ 不返回时长**

响应里没有 duration 字段。必须从音频数据算（见 audio_probe）。
"""

from __future__ import annotations

import os
import time

import requests

from generation.providers.audio_probe import probe_duration_ms, probe_format
from generation.providers.base import (
    ProviderNotConfiguredError,
    TTSAuthError,
    TTSError,
    TTSParseError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
    TTSOptions,
)
from storage.audio_store import SynthesizedAudio

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com"
SYNTH_PATH = "/api/v1/services/audio/tts/SpeechSynthesizer"
CUSTOM_PATH = "/api/v1/services/audio/tts/customization"
DEFAULT_MODEL = "cosyvoice-v3.5-plus"

# 超时预算（与 B 的播放器口径对齐）
#
# 定这两个数的依据：
#   合成  270 字 → 50 秒音频，实测耗时 35 秒。60 秒够；超了就是出问题。
#   下载  平台内网 OSS，1MB 文件正常 1-2 秒。30 秒下不了就是出问题。
#
# 不能让单帧等比放大：原来 120+120 秒 × 重试 3 次 = 12 分钟，
# 一个 5 帧任务能拖到半小时。
SYNTH_TIMEOUT = 60
DOWNLOAD_TIMEOUT = 30


class CosyVoiceProvider:
    """阿里云 CosyVoice。"""

    name = "cosyvoice"

    def __init__(
        self,
        config=None,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        """
        凭证来源优先级：显式参数 > TTS_API_KEY（框架通用）> DASHSCOPE_API_KEY（阿里云专有）

        两套变量都支持：框架用 TTS_API_KEY 保持供应商无关，
        但阿里云用户习惯 DASHSCOPE_API_KEY，不能强求他改。
        """
        cfg = config
        self._api_key = (
            api_key
            or (getattr(cfg, "api_key", "") if cfg else "")
            or os.environ.get("DASHSCOPE_API_KEY", "")
        )
        self._base_url = (
            base_url
            or (getattr(cfg, "endpoint", "") if cfg else "")
            or os.environ.get("DASHSCOPE_BASE_URL")
            or DEFAULT_BASE_URL
        ).rstrip("/")
        self._model = model or os.environ.get("COSYVOICE_MODEL") or DEFAULT_MODEL

    # ---------- 协议实现 ----------

    @property
    def default_voice(self) -> str:
        """默认音色。

        取自 TTS_VOICE_ID —— 品牌音色是**一次性配置**，
        不在每次生成时创建（音色创建要调独立接口、等待审核）。
        """
        return os.environ.get("TTS_VOICE_ID", "")

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def synthesize(
        self,
        text: str,
        voice: str,
        options: TTSOptions | None = None,
    ) -> SynthesizedAudio:
        if not self._api_key:
            raise ProviderNotConfiguredError(
                "未配置 DASHSCOPE_API_KEY，CosyVoice 不可用"
            )
        if not text.strip():
            raise TTSError("待合成文本为空", retryable=False)
        if not voice:
            raise TTSError("未指定音色（voice_id）", retryable=False)

        opts = options or TTSOptions(voice=voice)
        fmt = (opts.audio_format or "mp3").lower()
        sample_rate = opts.sample_rate or 24000

        # 关键：format / sample_rate 放 input 里
        payload: dict = {
            "model": self._model,
            "input": {
                "text": text,
                "voice": voice,
                "format": fmt,
            },
            "sample_rate": sample_rate,
        }
        # 语速是顶层参数（文档如此），不是 input 里的
        if opts.speed is not None:
            payload["rate"] = max(0.5, min(2.0, float(opts.speed)))

        raw = self._post(SYNTH_PATH, payload)
        audio = self._extract_audio_ref(raw)
        audio_bytes = self._download(audio["url"])

        # 不信供应商报的格式，看字节
        actual_format = probe_format(audio_bytes) or fmt
        duration_ms = probe_duration_ms(audio_bytes)

        return SynthesizedAudio(
            audio_bytes=audio_bytes,
            audio_format=actual_format,
            duration_ms=duration_ms,
            provider=self.name,
            provider_audio_id=audio.get("id"),
        )

    # ---------- 内部 ----------

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _post(self, path: str, payload: dict) -> dict:
        url = f"{self._base_url}{path}"
        try:
            resp = requests.post(
                url, headers=self._headers(), json=payload, timeout=SYNTH_TIMEOUT
            )
        except requests.Timeout as exc:
            raise TTSTimeoutError(f"CosyVoice 请求超时（{SYNTH_TIMEOUT}s）") from exc
        except requests.RequestException as exc:
            raise TTSProviderError(
                f"CosyVoice 网络错误：{type(exc).__name__}", retryable=True
            ) from exc

        if resp.status_code == 200:
            try:
                return resp.json()
            except ValueError as exc:
                raise TTSParseError("CosyVoice 返回的不是 JSON") from exc

        self._raise_for_status(resp)

    def _raise_for_status(self, resp: requests.Response) -> None:
        """把 HTTP 状态和业务错误码翻译成具体异常。

        注意异常消息里**不能出现 API key** —— 阿里云的错误信息有时会回显
        请求头片段，所以只取 code 和 message，不拼整个响应体。
        """
        code = ""
        message = ""
        try:
            body = resp.json()
            code = str(body.get("code", ""))
            message = str(body.get("message", ""))[:200]
        except ValueError:
            message = resp.text[:200]

        detail = f"{code}: {message}" if code else message or f"HTTP {resp.status_code}"

        if resp.status_code in (401, 403):
            raise TTSAuthError(f"CosyVoice 鉴权失败（{detail}）")
        if resp.status_code == 429:
            raise TTSRateLimitError(f"CosyVoice 限流（{detail}）")
        if resp.status_code in (400, 404):
            # 400 多半是参数错（音色不匹配、文本超长），重试没用
            raise TTSError(f"CosyVoice 参数错误（{detail}）", retryable=False)
        if resp.status_code >= 500:
            raise TTSProviderError(f"CosyVoice 服务异常（{detail}）", retryable=True)
        raise TTSProviderError(f"CosyVoice 未知错误 {resp.status_code}（{detail}）")

    def _extract_audio_ref(self, raw: dict) -> dict:
        """从响应里取音频引用。

        非流式：output.audio.url
        流式：  output.audio.data（base64）

        这个 provider 只用非流式，但要能识别出「返回了空 data 却没 url」
        这种异常，否则会拿着空字节去存。
        """
        output = raw.get("output") or {}
        audio = output.get("audio") or {}
        url = audio.get("url")
        data = audio.get("data")

        if not url and not data:
            finish = output.get("finish_reason", "?")
            raise TTSParseError(f"CosyVoice 响应里没有音频（finish_reason={finish}）")

        if not url:
            raise TTSParseError(
                "CosyVoice 返回了 base64 音频但没有 URL，"
                "当前实现只处理 URL 模式，请检查是否误用了流式接口"
            )

        return audio

    def _download(self, url: str) -> bytes:
        """下载音频。

        临时 URL 会过期，所以合成完立刻下。

        **URL 过期要标 retryable=True，不能标 False。**

        虽然「同一个过期 URL 重试」确实永远不会成功，但上层的重试是
        重新调 synthesize() —— 那会拿到一个新 URL。所以对这种错误
        标记可重试是**对的**，只是原因和网络抖动不同。

        如果标成不可重试，URL 一过期这一帧就直接废了，
        而其实重新合成一次就能好。
        """
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                resp = requests.get(url, timeout=DOWNLOAD_TIMEOUT)
                if resp.status_code == 200:
                    if not resp.content:
                        raise TTSParseError("CosyVoice 音频 URL 返回空内容")
                    return resp.content

                if resp.status_code in (403, 404):
                    # OSS 签名过期或对象不存在。重试同一个 URL 没用，
                    # 但上层重新合成会拿到新 URL —— 所以标可重试。
                    raise TTSProviderError(
                        f"音频 URL 不可用（HTTP {resp.status_code}），"
                        f"可能已过期；重新合成可获取新地址",
                        retryable=True,
                    )

                last_exc = TTSProviderError(
                    f"下载音频失败（HTTP {resp.status_code}）", retryable=True
                )
            except requests.RequestException as exc:
                last_exc = TTSProviderError(
                    f"下载音频网络错误：{type(exc).__name__}", retryable=True
                )
            if attempt == 0:
                time.sleep(0.5)

        raise last_exc or TTSProviderError("下载音频失败", retryable=True)


def build(config=None) -> CosyVoiceProvider:
    """供 registry 调用。

    注意：这里不校验凭证。没配 key 也要能构造出实例，
    让 is_configured() 返回 False，调用时再抛 ProviderNotConfiguredError。
    否则启动阶段就会因为缺 key 失败。
    """
    return CosyVoiceProvider(config=config)
