"""TTS Adapter：接口契约、缓存键、Mock 与服务商骨架的注入边界。"""
from __future__ import annotations

import pytest

from generation.tts_adapter import (
    DEFAULT_FORMAT,
    AudioResult,
    HttpTTSAdapter,
    MockTTSAdapter,
    TTSError,
    estimated_duration_ms,
    tts_cache_key,
)


def test_audio_result_contract_fields():
    result = AudioResult(audio_url="/media/audio/a1", duration_ms=4300)
    assert result.audio_url == "/media/audio/a1"
    assert result.duration_ms == 4300
    assert result.format == DEFAULT_FORMAT
    assert result.cached is False


def test_cache_key_normalizes_whitespace():
    assert tts_cache_key("  第一帧  旁白 ", "v1") == tts_cache_key("第一帧 旁白", "v1")


def test_cache_key_varies_by_text_voice_format():
    base = tts_cache_key("同一句", "v1")
    assert base != tts_cache_key("另一句", "v1")
    assert base != tts_cache_key("同一句", "v2")
    assert base != tts_cache_key("同一句", "v1", "wav")


def test_estimated_duration_matches_timeline_fallback():
    assert estimated_duration_ms("一二三四") == 2000  # 与 Script.recalc_timeline 同一下限
    assert estimated_duration_ms("一" * 45) == 10000


def test_mock_adapter_uses_injected_url_resolver():
    adapter = MockTTSAdapter(url_resolver=lambda audio_id: f"/media/audio/{audio_id}")
    result = adapter.synthesize("第一帧旁白", "v1", {})
    assert result.audio_url is not None
    assert result.audio_url.startswith("/media/audio/tts_")
    assert result.duration_ms > 0
    assert result.audio_id == f"tts_{tts_cache_key('第一帧旁白', 'v1', DEFAULT_FORMAT)}"


def test_mock_adapter_without_resolver_never_invents_url():
    result = MockTTSAdapter().synthesize("第一帧旁白", "v1", {})
    assert result.audio_url is None
    assert result.duration_ms > 0


def test_mock_adapter_retryable_failure():
    adapter = MockTTSAdapter(url_resolver=lambda x: f"/media/audio/{x}", fail_times=1)
    with pytest.raises(TTSError) as first:
        adapter.synthesize("旁白", "v1", {})
    assert first.value.retryable is True
    assert adapter.synthesize("旁白", "v1", {}).duration_ms > 0


def test_mock_adapter_options_can_pin_duration():
    result = MockTTSAdapter().synthesize("任意旁白", "v1", {"duration_ms": 4321})
    assert result.duration_ms == 4321


def test_http_adapter_uses_injected_services_without_holding_credentials():
    seen = {}

    def transport(endpoint, headers, payload):
        seen.update(endpoint=endpoint, headers=headers, payload=payload)
        return {"data": {"audio": {"id": "audio_9", "ms": 4300}}}

    adapter = HttpTTSAdapter(
        provider_name="cosyvoice-v3-flash",
        endpoint="https://example.invalid/tts",
        token_provider=lambda: "SECRET_FROM_C",
        transport=transport,
        parse_response=lambda resp: (resp["data"]["audio"]["id"], resp["data"]["audio"]["ms"]),
        url_resolver=lambda audio_id: f"/media/audio/{audio_id}",
    )
    result = adapter.synthesize("中文旁白", "v1", {"speed": 1.0})

    assert result.audio_url == "/media/audio/audio_9"
    assert result.duration_ms == 4300
    assert seen["payload"]["input"]["text"] == "中文旁白"
    assert seen["payload"]["voice"] == "v1"
    assert seen["payload"]["model"] == "cosyvoice-v3-flash"
    assert seen["headers"]["Authorization"] == "Bearer SECRET_FROM_C"
    # B 不保存凭证：适配器自身状态里不能出现密钥
    assert "SECRET_FROM_C" not in repr(vars(adapter))


def test_http_adapter_rejects_missing_c_injection():
    with pytest.raises(ValueError, match="token_provider"):
        HttpTTSAdapter(
            provider_name="cosyvoice-v3-flash",
            endpoint="https://example.invalid/tts",
            token_provider=None,
            transport=lambda *a: {},
            parse_response=lambda r: ("a", 1),
            url_resolver=lambda i: i,
        )


def test_http_adapter_invalid_response_is_not_retryable():
    adapter = HttpTTSAdapter(
        provider_name="cosyvoice-v3-flash",
        endpoint="https://example.invalid/tts",
        token_provider=lambda: "token",
        transport=lambda *a: {},
        parse_response=lambda r: ("", 0),
        url_resolver=lambda i: i,
    )
    with pytest.raises(TTSError) as exc:
        adapter.synthesize("旁白", "v1", {})
    assert exc.value.retryable is False
