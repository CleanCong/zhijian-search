"""内测埋点：事件契约与写入。

## 为什么只做六类事件

B 要判断「用户有没有看懂、有没有查证、信不信」，需要的是**行为是否发生**，
不是页面停留时长这类代理指标。六类事件各自对应一个可追问的问题：

    question_submitted    用户真的提了问题（而不是只看示例）
    explanation_opened    用户把讲解展开/播放了
    source_viewed         用户点开过来源 —— 「愿意查证」的直接证据
    controversy_expanded  用户去看了争议 —— 说明他能意识到「有分歧」
    followup_asked        用户追问了 —— 说明产生了新的疑问
    feedback_submitted    用户主动反馈 —— 质量问题的主要来源

## 不做什么

不接第三方分析平台、不做用户标识、不存 IP。
session_id 由前端生成，只用于把同一人的行为串起来，不能反查身份。
"""

from __future__ import annotations

import json

from storage.repositories import event_repo

ALLOWED_EVENTS = {
    "question_submitted",
    "explanation_opened",
    "source_viewed",
    "controversy_expanded",
    "followup_submitted",
    "feedback_submitted",
}

# 任务书口径是 followup_submitted；早期联调用过 followup_asked。
# 两个都收，但写入时归一到同一个名字 —— 否则同一行为会被统计成两个事件。
EVENT_ALIASES = {"followup_asked": "followup_submitted"}

MAX_BATCH = 20
MAX_PROPS_CHARS = 2000
MAX_ID_CHARS = 64


def submit(events: list[dict]) -> dict:
    """校验并写入一批事件。

    整批不做「全成功或全失败」：单条非法只丢单条，
    返回 rejected 明细让 B 能定位是哪个字段写错了。
    """
    if not events:
        return {"accepted": 0, "rejected": [], "total": 0}
    if len(events) > MAX_BATCH:
        return {
            "accepted": 0,
            "rejected": [{"index": None, "reason": f"单批最多 {MAX_BATCH} 条，收到 {len(events)} 条"}],
            "total": len(events),
        }

    valid: list[dict] = []
    rejected: list[dict] = []

    for index, item in enumerate(events):
        raw_name = (item.get("event") or "").strip()
        name = EVENT_ALIASES.get(raw_name, raw_name)
        if name not in ALLOWED_EVENTS:
            rejected.append({"index": index, "reason": f"未知事件「{raw_name}」"})
            continue

        props = item.get("props") or {}
        if not isinstance(props, dict):
            rejected.append({"index": index, "reason": "props 必须是对象"})
            continue
        if len(json.dumps(props, ensure_ascii=False)) > MAX_PROPS_CHARS:
            rejected.append({"index": index, "reason": "props 过大"})
            continue

        ids_ok = True
        for field in ("session_id", "task_id", "package_id"):
            value = item.get(field)
            if value is not None and len(str(value)) > MAX_ID_CHARS:
                rejected.append({"index": index, "reason": f"{field} 过长"})
                ids_ok = False
                break
        if not ids_ok:
            continue

        valid.append({
            "event_name": name,
            "session_id": (item.get("session_id") or None),
            "task_id": (item.get("task_id") or None),
            "package_id": (item.get("package_id") or None),
            "props": props,
            "client_ts": (item.get("ts") or None),
        })

    accepted = event_repo.add_many(valid) if valid else 0
    return {"accepted": accepted, "rejected": rejected, "total": len(events)}


def summary(days: int = 7, recent_limit: int = 20) -> dict:
    data = event_repo.summary(days=days, recent_limit=recent_limit)
    data["allowed_events"] = sorted(ALLOWED_EVENTS)
    return data
