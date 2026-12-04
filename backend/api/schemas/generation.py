"""生成相关接口的响应模型。

为什么必须定义这些模型，而不是直接返回 dict：

    ApiResponse.data 是 Any
      → OpenAPI 里整个响应结构是 {}
      → 前端 gen:types 生成的类型没有约束力
      → B 的「类型统一」任务无法完成

**这里定义的每个字段都要能在 OpenAPI 里生成 $ref**，
前端才能静态访问 package.claims / script.scenes 这些嵌套字段。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from api.schemas.response import ApiError
from models import KnowledgePackage, Script


class StageInfo(BaseModel):
    """任务阶段记录。"""

    stage: str
    status: str
    started_at: str | None = None
    duration_ms: int | None = None


class GenerationResultData(BaseModel):
    """任务完成后的完整结果。

    package 和 script 是 A 和 B 的核心交付物，
    必须用真实模型而不是 unknown —— 否则前端拿到的类型没有约束力。
    """

    task_id: str
    package_id: str | None = None
    script_id: str | None = None
    depth: str
    status: str
    warnings: list[str] = Field(default_factory=list)
    # 不影响任务状态的提示（检索摘要、知识质量提示）。
    # 与 warnings 分开：warnings 里的内容会让任务变成 partial_failed。
    notes: list[str] = Field(default_factory=list)

    package: KnowledgePackage | None = None
    script: Script | None = None

    trace: list[StageInfo] = Field(default_factory=list)


class GenerationResultResponse(BaseModel):
    success: bool = True
    data: GenerationResultData | None = None
    error: ApiError | None = None
    request_id: str = ""


class GenerationTaskData(BaseModel):
    """创建任务 / 查询状态的返回。"""

    task_id: str
    status: str
    progress: int = 0
    message: str = ""
    current_stage: str | None = None
    query: str | None = None
    depth: str | None = None
    stages: list[StageInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    error: dict | None = None
    package_id: str | None = None
    script_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class GenerationTaskResponse(BaseModel):
    success: bool = True
    data: GenerationTaskData | None = None
    error: ApiError | None = None
    request_id: str = ""


class SwitchDepthData(BaseModel):
    script_id: str
    package_id: str
    depth: str
    status: str
    cached: bool
    scenes: list[dict] = Field(default_factory=list)


class SwitchDepthResponse(BaseModel):
    success: bool = True
    data: SwitchDepthData | None = None
    error: ApiError | None = None
    request_id: str = ""


class KnowledgePackageResponse(BaseModel):
    success: bool = True
    data: KnowledgePackage | None = None
    error: ApiError | None = None
    request_id: str = ""


class RelatedQuestionsData(BaseModel):
    items: list[dict] = Field(default_factory=list)


class RelatedQuestionsResponse(BaseModel):
    success: bool = True
    data: RelatedQuestionsData | None = None
    error: ApiError | None = None
    request_id: str = ""


class AskData(BaseModel):
    """追问响应。

    M3 冻结契约：grounding 三分类是产品安全边界，
    不是模型自报标签 —— 由 C 的 GroundingDecider 确定性判定。

    命名用 evidence，不用 cached_evidence：
    cached 会被误读成缓存命中，但这里表达的是知识依据类型。
    """

    answer: str
    grounding: Literal["evidence", "inference", "unknown"] = "unknown"
    evidence_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)

    # 前端过渡字段，M3-4 集成完成后移除
    sources: list[dict] = Field(default_factory=list)
    need_more_retrieval: bool = False
    placeholder: bool = False


class AskResponse(BaseModel):
    success: bool = True
    data: AskData | None = None
    error: ApiError | None = None
    request_id: str = ""


class HealthData(BaseModel):
    status: str
    service: str
    version: str
    schema_version: str
    python: str
    server_time: str
    features: dict[str, bool] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    success: bool = True
    data: HealthData | None = None
    error: ApiError | None = None
    request_id: str = ""


class CancelData(BaseModel):
    task_id: str
    status: str


class CancelResponse(BaseModel):
    success: bool = True
    data: CancelData | None = None
    error: ApiError | None = None
    request_id: str = ""


class HotData(BaseModel):
    items: list[dict] = Field(default_factory=list)
    placeholder: bool = False
    note: str | None = None


class HotResponse(BaseModel):
    success: bool = True
    data: HotData | None = None
    error: ApiError | None = None
    request_id: str = ""
