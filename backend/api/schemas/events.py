"""内测埋点请求/响应模型。

字段保持宽松（全部可选），因为前端在不同交互点能拿到的上下文不一样：
提交问题时有 task_id，展开争议时可能只有 package_id。
硬要求在某个事件里必须带 task_id，只会让 B 在上报时编造一个空值。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EventItem(BaseModel):
    event: str = Field(description="事件名，必须在白名单内")
    session_id: str | None = Field(default=None, description="前端生成的匿名会话 ID")
    task_id: str | None = None
    package_id: str | None = None
    ts: str | None = Field(default=None, description="客户端时间，ISO 或毫秒时间戳字符串")
    # 用 Any 而不是 dict：一批里某条 props 写错时，只丢那一条并返回 index，
    # 不要让整批 422。合法性由 services/event_service.py 逐条校验。
    props: Any = Field(default_factory=dict, description="事件附带的少量上下文，应为对象")


class EventBatch(BaseModel):
    events: list[EventItem] = Field(default_factory=list, description="单批最多 20 条")
