"""供应商配置。

## 两条安全要求

1. **凭证只从环境变量读**，不写进代码、不提交、不进日志
2. **日志脱敏** —— 打印配置时必须把 key 换成 `***`

## 允许未配置

启动时 `TTS_PROVIDER` 为空是合法的（前端还没接音频）。
只有真正调用合成时才要求配置齐全 —— 这样开发环境的服务能正常起。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from generation.providers.base import ProviderNotConfiguredError

# 环境变量名（统一前缀，避免和别的服务撞）
ENV_PROVIDER = "TTS_PROVIDER"
ENV_API_KEY = "TTS_API_KEY"
ENV_ENDPOINT = "TTS_ENDPOINT"
ENV_REGION = "TTS_REGION"
ENV_TIMEOUT = "TTS_TIMEOUT_S"


@dataclass
class ProviderConfig:
    """一个供应商的运行配置。"""

    name: str = ""
    api_key: str = ""
    endpoint: str = ""
    region: str = ""
    timeout_s: float = 30.0
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "ProviderConfig":
        """从环境变量读。缺失的字段留空，由 validate() 在调用时检查。"""
        return cls(
            name=os.environ.get(ENV_PROVIDER, "").strip(),
            api_key=os.environ.get(ENV_API_KEY, "").strip(),
            endpoint=os.environ.get(ENV_ENDPOINT, "").strip(),
            region=os.environ.get(ENV_REGION, "").strip(),
            timeout_s=float(os.environ.get(ENV_TIMEOUT, "30") or 30),
        )

    def validate(self) -> None:
        """启用时校验。缺什么就明确说缺什么。"""
        missing = []
        if not self.name:
            missing.append(ENV_PROVIDER)
        if not self.api_key:
            missing.append(ENV_API_KEY)
        if not self.endpoint:
            missing.append(ENV_ENDPOINT)

        if missing:
            raise ProviderNotConfiguredError(
                f"TTS 供应商未配置，缺少：{', '.join(missing)}。"
                f"调用合成前请在环境变量里补齐（不要写进代码）"
            )

    def redacted(self) -> dict:
        """日志用。**key 只显示前 4 位**，够判断是哪一把，不够泄露。"""
        key = self.api_key
        masked = f"{key[:4]}***" if len(key) > 4 else ("***" if key else "")
        return {
            "provider": self.name or "(未配置)",
            "endpoint": self.endpoint,
            "region": self.region,
            "api_key": masked,
            "timeout_s": self.timeout_s,
        }

    def __repr__(self) -> str:                       # pragma: no cover
        return f"ProviderConfig({self.redacted()})"
