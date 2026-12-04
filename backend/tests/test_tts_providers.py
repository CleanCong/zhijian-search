"""TTS 供应商层。

不调真实服务：用 httpx.MockTransport 模拟各种响应，
验证「错误分类是否正确」和「未配置是否明确失败」。
"""

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from generation.providers import (  # noqa: E402
    HttpTransport,
    ProviderConfig,
    ProviderNotConfiguredError,
    TTSAuthError,
    TTSError,
    TTSOptions,
    TTSParseError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
    available,
    get_provider,
    register,
    reset,
    set_active,
)
from generation.providers import mock as mock_mod  # noqa: E402
from storage.audio_store import LocalAudioStorage  # noqa: E402


@pytest.fixture(autouse=True)
def clean_registry(monkeypatch):
    # 「未配置」用例必须自己把环境清干净：
    # 开发机的 backend/.env 现在启动即加载，TTS_PROVIDER 会一直在环境里，
    # 不清的话测的是这台机器的配置，不是代码的行为。
    for var in ("TTS_PROVIDER", "TTS_API_KEY", "TTS_ENDPOINT"):
        monkeypatch.delenv(var, raising=False)
    reset()
    yield
    reset()


# ---------------- 配置与注册 ----------------

def test_not_configured_raises_clearly():
    """没配供应商必须明确报错，不能返回空对象。"""
    with pytest.raises(ProviderNotConfiguredError, match="未指定 TTS 供应商"):
        get_provider()


def test_unknown_provider_raises():
    with pytest.raises(ProviderNotConfiguredError, match="未注册"):
        set_active("cosyvoice")
    assert available() == []


def test_register_and_use():
    register("mock", mock_mod.build)
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))
    assert p.name == "mock"


def test_missing_env_raises_with_variable_names():
    register("mock", mock_mod.build)
    set_active("mock")
    with pytest.raises(ProviderNotConfiguredError, match="TTS_API_KEY"):
        get_provider(ProviderConfig(name="mock", api_key="", endpoint="e"))


def test_config_redacts_key():
    cfg = ProviderConfig(name="x", api_key="sk-abcdef123456", endpoint="https://e")
    assert "abcdef123456" not in str(cfg.redacted())
    assert cfg.redacted()["api_key"].endswith("***")


# ---------------- Mock 供应商 ----------------

def test_mock_synthesize_success():
    register("mock", mock_mod.build)
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))

    a = p.synthesize("你好", "v1", TTSOptions(voice="v1"))
    assert a.audio_bytes is not None and len(a.audio_bytes) > 0
    assert a.audio_format == "mp3"
    assert a.duration_ms == 2000
    assert a.provider == "mock"


def test_mock_empty_text_rejected():
    register("mock", mock_mod.build)
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))
    with pytest.raises(TTSError, match="空文本"):
        p.synthesize("   ", "v1")


def test_mock_fail_then_succeed():
    """模拟供应商抖动：前两次失败，第三次成功。"""
    register("mock", lambda cfg: mock_mod.MockProvider(cfg, fail_times=2))
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))

    for _ in range(2):
        with pytest.raises(TTSError) as exc:
            p.synthesize("你好", "v1")
        assert exc.value.retryable is True
    assert p.synthesize("你好", "v1") is not None


# ---------------- HTTP 传输错误分类 ----------------

def make_transport(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return HttpTransport(client=client)


def test_timeout_maps_to_timeout_error():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(TTSTimeoutError) as exc:
        make_transport(handler).post("https://e", payload={})
    assert exc.value.retryable is True


def test_401_maps_to_auth_error():
    t = make_transport(lambda r: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(TTSAuthError) as exc:
        t.post("https://e", payload={})
    assert exc.value.retryable is False       # 认证错重试没用


def test_429_maps_to_rate_limit():
    t = make_transport(lambda r: httpx.Response(429))
    with pytest.raises(TTSRateLimitError) as exc:
        t.post("https://e", payload={})
    assert exc.value.retryable is True


def test_500_maps_to_provider_error_retryable():
    t = make_transport(lambda r: httpx.Response(503))
    with pytest.raises(TTSProviderError) as exc:
        t.post("https://e", payload={})
    assert exc.value.retryable is True


def test_non_json_maps_to_parse_error():
    t = make_transport(lambda r: httpx.Response(200, text="<html>oops</html>"))
    with pytest.raises(TTSParseError, match="不是 JSON"):
        t.post("https://e", payload={})


def test_json_array_maps_to_parse_error():
    t = make_transport(lambda r: httpx.Response(200, json=[1, 2, 3]))
    with pytest.raises(TTSParseError, match="不是对象"):
        t.post("https://e", payload={})


def test_error_body_not_leaked_in_message():
    """错误消息里不能出现响应体 —— 供应商可能在里面回显 key。"""
    t = make_transport(lambda r: httpx.Response(401, json={"key": "sk-secret-123"}))
    with pytest.raises(TTSAuthError) as exc:
        t.post("https://e", payload={})
    assert "sk-secret-123" not in str(exc.value)


def test_success_passes_through():
    t = make_transport(lambda r: httpx.Response(200, json={"audio": "base64...", "ms": 1200}))
    data = t.post("https://e", payload={"text": "hi"})
    assert data["ms"] == 1200


# ---------------- 端到端：合成 → 存储 ----------------

def test_synthesize_then_store(tmp_path):
    """完整链路：provider 产出 → storage 落盘 → 拿到 URL。"""
    register("mock", mock_mod.build)
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))
    st = LocalAudioStorage(root=tmp_path)

    audio = p.synthesize("这是一段旁白", "longwan", TTSOptions(voice="longwan"))
    stored = st.store(audio, text="这是一段旁白", voice="longwan", model="mock")

    assert stored.audio_url.startswith("/media/audio/")
    assert stored.audio_url.endswith(".mp3")
    assert st.path_of(stored.audio_id) is not None


def test_store_failure_propagates(tmp_path, monkeypatch):
    """存储失败必须抛出去，不能被吞掉。"""
    from storage import audio_store as as_mod

    register("mock", mock_mod.build)
    set_active("mock")
    p = get_provider(ProviderConfig(name="mock", api_key="k", endpoint="e"))
    st = LocalAudioStorage(root=tmp_path)

    def boom(*a, **kw):
        raise as_mod.AudioStoreError("磁盘满了")

    monkeypatch.setattr(st, "_download", boom)
    audio = p.synthesize("x", "v1")
    audio.audio_bytes = None
    audio.source_url = "https://fake"

    with pytest.raises(as_mod.AudioStoreError, match="磁盘满了"):
        st.store(audio, text="x", voice="v1")
