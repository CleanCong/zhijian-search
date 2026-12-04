"""CosyVoice Provider 测试。

不调真实接口 —— 用假的 HTTP 响应测「错误翻译」和「参数位置」。
这两件事错了，线上表现分别是「重试一万次也没用」和「永远返回 WAV」。
"""

import pytest

from generation.providers.base import (
    ProviderNotConfiguredError,
    TTSAuthError,
    TTSOptions,
    TTSParseError,
    TTSProviderError,
    TTSRateLimitError,
)
from generation.providers.cosyvoice import CosyVoiceProvider
from generation.providers.audio_probe import probe_format
from tests.test_audio_probe import _make_mp3


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, content=b"", text=""):
        self.status_code = status_code
        self._json = json_data
        self.content = content
        self.text = text or (str(json_data) if json_data else "")

    def json(self):
        if self._json is None:
            raise ValueError("not json")
        return self._json


def _provider(monkeypatch, responses):
    """构造 provider，把 requests.post / get 替换成按顺序返回预设响应。"""
    p = CosyVoiceProvider(api_key="sk-test", base_url="https://example.test")
    queue = list(responses)

    def fake_post(url, headers=None, json=None, timeout=None):
        p.last_payload = json
        p.last_url = url
        return queue.pop(0)

    def fake_get(url, timeout=None):
        return queue.pop(0)

    monkeypatch.setattr("generation.providers.cosyvoice.requests.post", fake_post)
    monkeypatch.setattr("generation.providers.cosyvoice.requests.get", fake_get)
    return p


# ---------------- 参数位置 ----------------

def test_format_goes_inside_input(monkeypatch):
    """format 必须在 input 里。

    放顶层会被静默忽略，永远返回 WAV，体积大 2.4 倍。
    这个坑实测踩过，用测试钉住。
    """
    audio = _make_mp3(1.0)
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3", "id": "a1"}}}),
        FakeResponse(200, content=audio),
    ])
    p.synthesize("测试", "voice-1", TTSOptions(voice="voice-1", audio_format="mp3"))

    assert "format" in p.last_payload["input"], "format 必须在 input 里"
    assert p.last_payload["input"]["format"] == "mp3"
    assert "format" not in p.last_payload, "format 不能放顶层"


def test_sample_rate_also_in_payload(monkeypatch):
    audio = _make_mp3(1.0)
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3"}}}),
        FakeResponse(200, content=audio),
    ])
    p.synthesize("测试", "v", TTSOptions(voice="v", sample_rate=24000))
    assert p.last_payload["sample_rate"] == 24000


def test_voice_passed_in_input(monkeypatch):
    audio = _make_mp3(1.0)
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3"}}}),
        FakeResponse(200, content=audio),
    ])
    p.synthesize("测试", "my-voice-id", TTSOptions(voice="my-voice-id"))
    assert p.last_payload["input"]["voice"] == "my-voice-id"


# ---------------- 错误翻译 ----------------

def test_401_becomes_auth_error(monkeypatch):
    p = _provider(monkeypatch, [FakeResponse(401, {"code": "InvalidApiKey", "message": "bad key"})])
    with pytest.raises(TTSAuthError) as e:
        p.synthesize("测试", "v")
    assert e.value.retryable is False


def test_429_becomes_rate_limit(monkeypatch):
    p = _provider(monkeypatch, [FakeResponse(429, {"code": "Throttling", "message": "slow down"})])
    with pytest.raises(TTSRateLimitError) as e:
        p.synthesize("测试", "v")
    assert e.value.retryable is True


def test_500_becomes_provider_error(monkeypatch):
    p = _provider(monkeypatch, [FakeResponse(500, {"code": "InternalError", "message": "boom"})])
    with pytest.raises(TTSProviderError) as e:
        p.synthesize("测试", "v")
    assert e.value.retryable is True


def test_400_is_not_retryable(monkeypatch):
    """400 多半是音色不匹配或文本超长，重试没用。"""
    p = _provider(monkeypatch, [
        FakeResponse(400, {"code": "InvalidParameter", "message": "Invalid voice"})
    ])
    with pytest.raises(Exception) as e:
        p.synthesize("测试", "bad-voice")
    assert getattr(e.value, "retryable", None) is False


# ---------------- 响应解析 ----------------

def test_missing_audio_raises_parse_error(monkeypatch):
    p = _provider(monkeypatch, [FakeResponse(200, {"output": {"audio": {}}})])
    with pytest.raises(TTSParseError):
        p.synthesize("测试", "v")


def test_base64_only_response_explained(monkeypatch):
    """只返回 base64 不返回 URL —— 说明用错了流式接口，错误信息要说清楚。"""
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"data": "AAAA", "url": ""}}})
    ])
    with pytest.raises(TTSParseError) as e:
        p.synthesize("测试", "v")
    assert "流式" in str(e.value)


def test_empty_audio_bytes_raises(monkeypatch):
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3"}}}),
        FakeResponse(200, content=b""),
    ])
    with pytest.raises(TTSParseError):
        p.synthesize("测试", "v")


# ---------------- 未配置 ----------------

def test_no_key_fails_clearly(monkeypatch):
    # 显式传空 key 的意思就是「没配」。但开发机 .env 里有 DASHSCOPE_API_KEY，
    # 不清掉的话 provider 会回退到环境变量，测出来是「有 key」。
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    p = CosyVoiceProvider(api_key="")
    assert p.is_configured() is False
    with pytest.raises(ProviderNotConfiguredError) as e:
        p.synthesize("测试", "v")
    assert "DASHSCOPE_API_KEY" in str(e.value)


def test_empty_text_rejected(monkeypatch):
    p = _provider(monkeypatch, [])
    with pytest.raises(Exception):
        p.synthesize("   ", "v")


# ---------------- 格式以实际字节为准 ----------------

def test_reported_format_overridden_by_actual_bytes(monkeypatch):
    """供应商说 mp3，实际给 wav —— 以字节为准。

    这正是这个 provider 要防的事：不能信供应商报的格式。
    如果这里返回 wav，上层就知道要按 wav 存。
    """
    from tests.test_audio_probe import _make_wav
    wav_data = _make_wav(1.0)
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3"}}}),
        FakeResponse(200, content=wav_data),
    ])
    a = p.synthesize("测试", "v", TTSOptions(voice="v", audio_format="mp3"))
    assert a.audio_format == "wav", "实际是 WAV 就报 WAV"
    assert probe_format(a.audio_bytes) == "wav"


def test_duration_computed_from_bytes(monkeypatch):
    """供应商不返回时长，必须自己算。"""
    audio = _make_mp3(2.0, rate=24000, bitrate=160)
    p = _provider(monkeypatch, [
        FakeResponse(200, {"output": {"audio": {"url": "https://x/a.mp3"}}}),
        FakeResponse(200, content=audio),
    ])
    a = p.synthesize("测试", "v")
    assert a.duration_ms is not None
    assert abs(a.duration_ms - 2000) <= 150
