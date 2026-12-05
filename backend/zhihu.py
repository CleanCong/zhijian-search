"""知乎开放平台 CLI 封装。

把 subprocess 调用、编码处理、字段映射都收在这里，
上层（pipeline）只关心 normalize 之后的统一结构。
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import time
from pathlib import Path
from typing import Any

# CLI 路径：优先读环境变量，方便部署到服务器时改
CLI_PATH = os.environ.get(
    "ZHIHU_CLI_PATH",
    str(Path.home() / "AppData/Local/ZhihuCLI/current/zhihu-cli.exe"),
)

DEFAULT_TIMEOUT = 20
DEFAULT_COUNT = 10

# 知乎 CLI 不能在并发下调用。
#
# 实测：4 个进程同时 search，其中 2 个 stdout 为空、返回码 4；
# 单独调用每次都正常。流水线会同时发 3 个查询 × 2 个渠道，
# 于是整轮检索全部"CLI 无输出"→ 0 条证据 → 任务 failed。
# 这不是限流文案问题，是 CLI 内部串行要求，所以这里用锁兜住。
_CLI_LOCK = threading.Lock()

# 空输出时重试一次；CLI 偶发空返回，不必立刻判死
_CLI_RETRY = 1


class ZhihuError(RuntimeError):
    """知乎调用失败。上层据此走降级分支，不要让它冒成 500。"""


# 支持的检索渠道。CLI 的 search 命令后面跟的就是这个。
CHANNELS = ("zhihu", "global")


def search(query: str, count: int = DEFAULT_COUNT, channel: str = "zhihu",
           timeout: int = DEFAULT_TIMEOUT) -> list[dict[str, Any]]:
    """调一次 search，返回原始 Items 列表。

    Args:
        channel: "zhihu" 搜知乎社区（经验、观点、讨论）；
                 "global" 搜全网（新闻、官网、权威来源）。
                 需要观点比较用前者，需要事实/权威用后者，不要无条件都调。

    坑都在这里处理掉了：
    - 输出是 UTF-8，必须显式 decode，用系统默认编码会乱码
    - 单次最多 10 条，HasMore 恒为 false，不能翻页
    - Code != 0 视为失败，抛 ZhihuError 而不是返回空列表
    """
    if channel not in CHANNELS:
        raise ZhihuError(f"不支持的渠道 {channel}，可选：{CHANNELS}")

    if not Path(CLI_PATH).exists():
        raise ZhihuError(f"找不到知乎 CLI：{CLI_PATH}")

    # 串行执行：并发会让 CLI 静默返回空（实测返回码 4、stdout 为空）
    with _CLI_LOCK:
        raw = ""
        stderr = ""
        for attempt in range(_CLI_RETRY + 1):
            try:
                proc = subprocess.run(
                    [CLI_PATH, "search", channel, "--query", query, "--count", str(count)],
                    capture_output=True,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired as exc:
                raise ZhihuError(f"检索超时（{timeout}s）：{query}") from exc
            except OSError as exc:
                raise ZhihuError(f"无法执行 CLI：{exc}") from exc

            raw = proc.stdout.decode("utf-8", errors="replace").strip()
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()[:200]
            if raw:
                break
            if attempt < _CLI_RETRY:
                time.sleep(0.3)      # 让上一次调用彻底退出再试

    if not raw:
        raise ZhihuError(f"CLI 无输出，stderr：{stderr or '(空)'}")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ZhihuError(f"返回不是合法 JSON：{raw[:160]}") from exc

    if payload.get("Code") != 0:
        raise ZhihuError(f"接口返回异常：{payload.get('Message') or payload.get('Code')}")

    return (payload.get("Data") or {}).get("Items") or []


def _age_days(timestamp: Any) -> int | None:
    """知乎 CreateTime 是秒级时间戳，换算成距今天数。"""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return max(0, int((time.time() - ts) / 86400))


def _published_year(timestamp: Any) -> int | None:
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return time.localtime(ts).tm_year


def normalize(item: dict[str, Any]) -> dict[str, Any]:
    """把知乎原始条目映射成前端契约字段。

    只做映射与类型清洗，不做任何判断（判断在 filters 里）。
    """
    created = item.get("CreateTime")
    body = (item.get("ContentText") or "").strip()
    return {
        "id": str(item.get("ContentID") or item.get("Url") or ""),
        "title": (item.get("Title") or "").strip(),
        "content_text": body,
        "url": (item.get("Url") or "").split("?")[0],  # 去掉 utm 参数，给用户看得干净些
        "author_signature": (item.get("AuthorName") or "知乎用户").strip(),
        "author_badge": (item.get("AuthorBadgeText") or "").strip(),
        "vote_up_count": int(item.get("VoteUpCount") or 0),
        "comment_count": int(item.get("CommentCount") or 0),
        "content_type": (item.get("ContentType") or "Unknown"),
        "age_days": _age_days(created),
        "published_year": _published_year(created),
        "char_count": len(body),
        # 以下由后续阶段填充
        "is_ad_suspect": False,
        "reasons": [],
        "group": None,
        "sub_query": None,
    }
