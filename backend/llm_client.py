"""DeepSeek 调用封装。

为什么单独抽一个客户端，而不是各处自己拼 requests：

1. **JSON 模式会骗人**。设了 response_format=json_object，模型仍可能
   返回带 ```json 围栏的内容、或者在 JSON 前后加一句解释。
   每处都写一遍容错，迟早漏一个。
2. **截断是静默的**。max_tokens 不够时返回的 JSON 是半截，
   json.loads 报错，但你不知道是"模型不听话"还是"字被砍了"。
3. **用量要能算**。一次生成任务的预算约束（LLM ≤6 次）需要真实计数，
   不能靠事后猜。

用法：

    from llm_client import LLMClient

    llm = LLMClient()
    data = llm.chat_json(system="你是...", user="...", max_tokens=1200)
    if data is None:
        # 模型不可用或返回无法解析 —— 调用方决定降级策略
        ...
    print(llm.usage)   # {"calls": 1, "prompt_tokens": 812, "completion_tokens": 340}
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import requests
except ImportError:                                    # pragma: no cover
    requests = None


def load_env(path: Path | None = None) -> None:
    """从 backend/.env 读配置，不覆盖已有的环境变量。"""
    env_path = path or Path(__file__).parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())


class LLMError(Exception):
    """调用失败。调用方通常应该降级而不是崩溃。"""


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    failures: int = 0

    def as_dict(self) -> dict:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "failures": self.failures,
        }


@dataclass
class LLMClient:
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    timeout: int = 60
    max_retries: int = 1              # 失败重试次数；0 表示不重试
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self) -> None:
        load_env()
        self.api_key = self.api_key or os.environ.get("DEEPSEEK_API_KEY", "")
        self.base_url = (self.base_url or os.environ.get("DEEPSEEK_BASE_URL",
                                                          "https://api.deepseek.com")).rstrip("/")
        self.model = self.model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

    @property
    def available(self) -> bool:
        # LLM_DISABLED=1 是显式刹车：测试环境必须能确定性地"不调模型"。
        # 光靠清 DEEPSEEK_API_KEY 不够 —— main.py 启动会 load_env() 把 .env 读回来。
        if os.environ.get("LLM_DISABLED", "").strip().lower() in ("1", "true", "yes"):
            return False
        return bool(self.api_key) and requests is not None

    # ---------- 对外 ----------

    def chat(self, system: str, user: str, *, json_mode: bool = False,
             max_tokens: int = 1500, temperature: float = 0.2) -> str:
        """返回纯文本。失败抛 LLMError。"""
        if not self.available:
            raise LLMError("LLM 不可用：缺少 DEEPSEEK_API_KEY 或 requests 未安装")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code != 200:
                    raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")

                body = resp.json()
                choice = body["choices"][0]
                content = choice["message"]["content"] or ""

                self.usage.calls += 1
                u = body.get("usage") or {}
                self.usage.prompt_tokens += int(u.get("prompt_tokens") or 0)
                self.usage.completion_tokens += int(u.get("completion_tokens") or 0)

                # 截断时明确报错，别让调用方拿到半截 JSON 去猜
                if choice.get("finish_reason") == "length":
                    raise LLMError(
                        f"输出被截断（max_tokens={max_tokens}）。"
                        f"请减小单批输入量或提高 max_tokens"
                    )
                return content

            except LLMError:
                raise
            except Exception as exc:                       # noqa: BLE001
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))

        self.usage.failures += 1
        raise LLMError(f"调用失败（重试 {self.max_retries} 次）：{type(last_err).__name__} {last_err}")

    def chat_json(self, system: str, user: str, *, max_tokens: int = 1500,
                  temperature: float = 0.2) -> dict | list | None:
        """返回解析后的 JSON。**失败返回 None，不抛异常**。

        为什么这里吞掉异常：绝大多数调用点都需要「拿到就用，拿不到降级」，
        让每个调用点写 try/except 只会让代码变脏。
        需要知道失败原因时看 self.usage 或直接用 chat()。
        """
        try:
            text = self.chat(system, user, json_mode=True,
                             max_tokens=max_tokens, temperature=temperature)
        except LLMError:
            return None

        parsed = parse_json_loose(text)
        if parsed is None:
            # 一次补救：去掉 json_mode 再试一遍（有些模型在 json_mode 下行为更差）
            try:
                text = self.chat(system, user, json_mode=False,
                                 max_tokens=max_tokens, temperature=temperature)
                parsed = parse_json_loose(text)
            except LLMError:
                return None
        return parsed


_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_json_loose(text: str) -> dict | list | None:
    """尽量从模型输出里抠出 JSON。

    依次尝试：
    1. 直接解析
    2. 去掉 ```json 围栏
    3. 正则找第一个 {...} 或 [...]
    """
    text = (text or "").strip()
    if not text:
        return None

    for candidate in (text, _JSON_FENCE.sub("", text).strip()):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    for pattern in (r"\{[\s\S]*\}", r"\[[\s\S]*\]"):
        m = re.search(pattern, text)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                continue
    return None


def default_client() -> LLMClient:
    """便捷构造。测试里可以传假 key。"""
    return LLMClient()
