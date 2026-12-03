"""TTS 供应商适配层。

    base.py        抽象接口与错误分类
    config.py      环境配置（凭证脱敏）
    transport.py   HTTP 调用与异常翻译
    registry.py    注册与选择
    mock.py        假供应商（测试用）
    cosyvoice.py   阿里云 CosyVoice（真实供应商，M2-1）
    audio_probe.py 音频时长与格式探测
"""

from generation.providers.audio_probe import probe_duration_ms, probe_format
from generation.providers.base import (
    ProviderNotConfiguredError,
    TTSAuthError,
    TTSError,
    TTSOptions,
    TTSParseError,
    TTSProvider,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
)
from generation.providers.config import ProviderConfig
from generation.providers.registry import (
    available,
    get_active,
    get_provider,
    register,
    reset,
    set_active,
)
from generation.providers.transport import HttpTransport


def _register_builtin() -> None:
    """注册内置供应商。

    cosyvoice 无条件注册 —— 没配 key 时 is_configured() 返回 False，
    调用时才抛 ProviderNotConfiguredError。这样启动不会因为缺 key 失败，
    真要用的时候错误明确。
    """
    from generation.providers.cosyvoice import build as build_cosyvoice
    from generation.providers.mock import build as build_mock

    # mock 不需要凭证，永远可用。**不能漏** ——
    # 漏了的话 TTS_PROVIDER=mock 会报「未注册」，
    # 测试和本地开发就都得连真实供应商。
    register("mock", build_mock, requires_credentials=False)

    # requires_credentials=False：不让框架强制要 TTS_API_KEY。
    # 阿里云用户配的是 DASHSCOPE_API_KEY，要求他再配一份通用的没道理。
    # 凭证检查交给 provider 自己（is_configured / synthesize 里报错）。
    register("cosyvoice", build_cosyvoice, requires_credentials=False)


_register_builtin()


__all__ = [
    "TTSProvider", "TTSOptions",
    "TTSError", "ProviderNotConfiguredError", "TTSAuthError",
    "TTSRateLimitError", "TTSTimeoutError", "TTSProviderError", "TTSParseError",
    "ProviderConfig", "HttpTransport",
    "probe_duration_ms", "probe_format",
    "register", "get_provider", "available", "set_active", "get_active", "reset",
]
