"""Claim 抽取：把材料拆成原子主张。

## 三条硬约束

1. **预算 2 次**。默认每批 20 条，最多 2 次调用，即默认最多处理 40 条。
   实际容量 = batch_size × max_calls。超出容量的材料不处理，
   并在报告里记 dropped_evidence_ids + budget_exhausted —— 不能假装都抽完了。
2. **必须保留限定条件**。「2000 元档差距不大」和「差距不大」是两条 Claim，
   丢掉 scope/qualifiers 会让下游误判适用范围。
3. **允许跨材料归并同一命题，但不合并不同限定**。

   职责边界（容易被误解，写清楚）：

       A1（本模块）：模型能看到全部材料，对「明确相同、限定一致」的命题
                     做跨材料归并 —— 同一件事在多篇里出现，抽成一条，
                     origin_evidence_ids 填多篇。
       A2（claim_merger）：只做保守的字面级重复合并，不做语义推断。

   所以 A1 **不是**"完全不合并"，而是"不合并限定不同的"。
   早先的注释写成"只负责抽，合并交给 merger"，会让人以为 A1 不做语义归并，
   与实际 prompt 不符。

## 为什么不让模型直接输出 ClaimEvidence

抽取和关系判断是两次独立判断：
- 抽取回答"材料里有哪些主张"
- 关系判断回答"这条主张被哪些材料支持或反驳"

合在一起做，模型容易倾向于"抽那些好判断关系的"，会漏掉孤立但有价值的说法。

## origin_evidence_ids 的含义

只表示「这条主张是从哪几条材料里读出来的」，**不代表这些材料支持它**。
支持/反驳由 ClaimEvidence 决定。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from llm_client import LLMClient, parse_json_loose
from models import Claim, ClaimType, Evidence

# 每批材料数。实测 15 条会把同一件事抽到两批里各一条（跨批看不见彼此），
# 20 条能让 16 条材料一次处理完，重复从 14 条降到 11 条。
# 代价是单批 token 更多，材料特别长时可手动调小。
# Prompt 版本。改 SYSTEM_PROMPT 时必须递增 —— 否则缓存会命中旧结果。
EXTRACT_PROMPT_VERSION = "v1"

BATCH_SIZE = 20
MAX_CALLS = 2            # 预算：最多 2 次调用
# 与 Prompt 里的约定必须一致，否则模型按 60 字写、代码按 120 放，
# 等于两套标准。超长一律拒绝，**不做截断**——截断会改变命题含义。
MAX_CLAIM_CHARS = 60
MAX_EXPLANATION_CHARS = 20   # 说明文字，超长可截断（不影响命题）

SYSTEM_PROMPT = """从材料中提取「原子主张」。

一条主张 = 一个可以判断真假的命题。

要求：
1. 一条只讲一个意思。不要把「避障强」和「耗材贵」写进同一句。
2. **保留限定条件**：
   - scope 写适用范围（如「2000 元档」「固定翼巡航」「南方潮湿地区」），没有就 null
   - qualifiers 写前提条件（如「忽略黏性效应」「不考虑促销价」），没有就 []
   丢掉限定会让下游误以为这个结论适用于所有情况。
3. **相似但限定不同的说法要分开**，不要合并。例如：
   「2000 元档石头和追觅差距不大」与「石头的避障明显更好」
   是两条，不是一条。
4. 材料里没有明确主张的（纯背景、纯情绪、纯反问），不要硬抽。
5. claim_text 不超过 60 字（硬限制，超了会被丢弃），必须能判断真假。
   不要写「值得考虑」「因人而异」这类无法证伪的话。
   explanation 不超过 20 字。
6. **同一件事只抽一条**。多篇材料讲同一个意思的，合并成一条，
   origin_evidence_ids 填所有相关材料编号。
   但如果适用范围、前提条件、程度不同，必须分开各抽一条。
   例：多篇都说「升力超过重力就能起飞」→ 只抽一条，来源填多篇。
       一篇说「2000 元档差距不大」，另一篇说「4000 元档差距明显」→ 抽两条。
7. origin_evidence_ids 填材料编号（ev_xxx），至少一条。

严格输出 JSON：
{
  "claims": [
    {
      "claim_text": "...",
      "claim_type": "fact | mechanism | experience | opinion | recommendation",
      "explanation": "从材料哪里看出来的，20 字以内",
      "topic": "主题",
      "scope": "适用范围或 null",
      "qualifiers": ["前提条件"],
      "origin_evidence_ids": ["ev_xxx"]
    }
  ]
}"""


@dataclass
class ExtractReport:
    """抽取过程的体检报告，进 Trace。"""

    input_count: int = 0
    batches_planned: int = 0
    batches_done: int = 0
    calls: int = 0
    output_count: int = 0
    invalid_count: int = 0
    dropped_materials: int = 0        # 因预算没处理的材料数
    budget_exhausted: bool = False

    # 三个 ID 列表含义不同，不能混：
    #   selected  本次计划处理的材料（容量截断后剩下的）
    #   processed 实际完成抽取调用的批次所包含的材料
    #   dropped   因预算没进入计划的材料
    # LLM 不可用时 processed 必须为空 —— 否则 Trace 会虚报"已分析"。
    selected_evidence_ids: list[str] = field(default_factory=list)
    processed_evidence_ids: list[str] = field(default_factory=list)
    dropped_evidence_ids: list[str] = field(default_factory=list)

    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "input_count": self.input_count,
            "batches_planned": self.batches_planned,
            "batches_done": self.batches_done,
            "calls": self.calls,
            "output_count": self.output_count,
            "invalid_count": self.invalid_count,
            "dropped_materials": self.dropped_materials,
            "budget_exhausted": self.budget_exhausted,
            "selected_evidence_ids": self.selected_evidence_ids,
            "processed_evidence_ids": self.processed_evidence_ids,
            "dropped_evidence_ids": self.dropped_evidence_ids,
            "errors": self.errors,
        }

    def summary_line(self) -> str:
        s = f"{self.input_count} 条材料 → {self.output_count} 条主张（{self.calls} 次调用）"
        if self.dropped_materials:
            s += f"，{self.dropped_materials} 条材料因预算未处理"
        return s


def _build_user_prompt(batch: list[Evidence], query: str, start_no: int = 1) -> str:
    lines = []
    if query:
        lines.append(f"要回答的问题：{query}\n")
    lines.append("材料：")
    for i, ev in enumerate(batch, start_no):
        body = (ev.content or "").replace("\n", " ").strip()
        if len(body) > 500:
            body = body[:500] + "…"
        title = ev.title or "（无标题）"
        lines.append(f"[{ev.evidence_id}] {title}")
        lines.append(f"    来源：{ev.source_name or ev.source_type}　类型：{ev.content_type}")
        lines.append(f"    正文：{body}")
        lines.append("")
    return "\n".join(lines)


def _normalize_optional_text(value) -> str | None:
    """把 None / "null" / " none " / 空串 统一成 None。

    先 strip 再判断，避免 " null " 这种带空格的值漏过去变成字符串 "null"。
    只接受字符串或 None —— 不允许把对象自动转成字符串（那会变成脏数据）。
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"该字段只接受字符串或 null，收到 {type(value).__name__}")
    text = value.strip()
    if not text or text.lower() in {"null", "none", "n/a", "-"}:
        return None
    return text


def _to_claim(raw: dict, cid: str, allowed_evidence: set[str]) -> Claim:
    """把模型输出转成 Claim，并做校验。

    校验不通过会抛异常，由调用方计入 invalid。
    """
    text = (raw.get("claim_text") or "").strip()
    if not text:
        raise ValueError("claim_text 为空")
    if len(text) > MAX_CLAIM_CHARS:
        raise ValueError(f"claim_text 过长（{len(text)} 字），说明没切分")

    ctype = raw.get("claim_type")
    if ctype not in {"fact", "mechanism", "experience", "opinion", "recommendation"}:
        ctype = "fact"

    # origin 必须是列表，元素必须存在于本批材料
    raw_origin = raw.get("origin_evidence_ids")
    if not isinstance(raw_origin, list):
        raise ValueError("origin_evidence_ids 必须是列表")
    origin = [str(e) for e in raw_origin if isinstance(e, str) and e in allowed_evidence]
    if not origin:
        raise ValueError("没有有效的 origin_evidence_ids")

    raw_quals = raw.get("qualifiers")
    if raw_quals is None:
        quals: list[str] = []
    elif isinstance(raw_quals, list):
        # 每一项必须是字符串。模型偶尔会返回 {"condition": "低速"} 这种对象，
        # str() 之后会变成 "{'condition': '低速'}"，这不是限定条件，是脏数据。
        if not all(isinstance(q, str) for q in raw_quals):
            raise ValueError("qualifiers 含非字符串元素")
        quals = [q.strip() for q in raw_quals if q.strip()]
    else:
        raise ValueError("qualifiers 必须是列表")

    explanation = str(raw.get("explanation") or "").strip()
    if len(explanation) > MAX_EXPLANATION_CHARS:
        # 说明文字超长只截断，不影响命题本身；claim_text 超长才拒绝
        explanation = explanation[:MAX_EXPLANATION_CHARS]

    return Claim(
        claim_id=cid,
        claim_text=text,
        claim_type=ctype,                      # type: ignore[arg-type]
        explanation=explanation,
        topic=_normalize_optional_text(raw.get("topic")),
        scope=_normalize_optional_text(raw.get("scope")),
        qualifiers=quals,
        origin_evidence_ids=list(dict.fromkeys(origin)),
    )


def extract_claims(
    evidences: list[Evidence],
    query: str = "",
    batch_size: int = BATCH_SIZE,
    max_calls: int = MAX_CALLS,
    llm: LLMClient | None = None,
) -> tuple[list[Claim], ExtractReport]:
    """从材料抽取 Claim。

    Args:
        evidences: 材料列表。超过 max_calls × batch_size 的部分不处理。
        max_calls: 硬预算，默认 2。

    Returns:
        (Claim 列表, 报告)。失败批次会在报告里记明，不会抛异常。
    """
    # 先卡类型再卡范围。用 type(x) is int 而不是 isinstance：
    # Python 里 bool 是 int 的子类，isinstance(True, int) 为真，
    # max_calls=True 会被当成 1 悄悄通过。
    if type(max_calls) is not int:
        raise ValueError(f"max_calls 必须是整数，收到 {type(max_calls).__name__}")
    if type(batch_size) is not int:
        raise ValueError(f"batch_size 必须是整数，收到 {type(batch_size).__name__}")

    # 预算与批次是项目级约束，调用方不能放大
    if max_calls < 0 or max_calls > MAX_CALLS:
        raise ValueError(f"max_calls 必须在 0 到 {MAX_CALLS} 之间，收到 {max_calls}")
    if batch_size <= 0 or batch_size > 50:
        raise ValueError(f"batch_size 必须在 1 到 50 之间，收到 {batch_size}")

    report = ExtractReport(input_count=len(evidences))
    if not evidences:
        return [], report

    capacity = batch_size * max_calls
    if len(evidences) > capacity:
        report.dropped_materials = len(evidences) - capacity
        report.budget_exhausted = True
        report.dropped_evidence_ids = [e.evidence_id for e in evidences[capacity:]]
        report.errors.append(
            f"材料 {len(evidences)} 条超过预算容量 {capacity} 条，"
            f"后 {report.dropped_materials} 条未处理："
            f"{', '.join(report.dropped_evidence_ids[:5])}"
            f"{'…' if len(report.dropped_evidence_ids) > 5 else ''}"
        )
        evidences = evidences[:capacity]

    report.selected_evidence_ids = [e.evidence_id for e in evidences]

    batches = [evidences[i:i + batch_size] for i in range(0, len(evidences), batch_size)]
    report.batches_planned = len(batches)

    client = llm or LLMClient()
    if not client.available:
        report.errors.append("LLM 不可用，未执行抽取")
        return [], report

    claims: list[Claim] = []
    for bi, batch in enumerate(batches, 1):
        allowed = {ev.evidence_id for ev in batch}
        try:
            raw = client.chat_json(
                system=SYSTEM_PROMPT,
                user=_build_user_prompt(batch, query),
                max_tokens=2400,
                temperature=0,        # 抽取要求稳定可复现，不要随机性
            )
        except Exception as exc:                          # noqa: BLE001
            report.errors.append(f"第 {bi} 批调用异常：{type(exc).__name__}")
            continue
        finally:
            report.calls += 1

        if raw is None:
            report.errors.append(f"第 {bi} 批返回无法解析")
            continue

        items = raw.get("claims") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            report.errors.append(f"第 {bi} 批结构不对：期望 {{'claims': [...]}}")
            continue

        ok = 0
        for item in items:
            if not isinstance(item, dict):
                report.invalid_count += 1
                continue
            try:
                cid = f"cl_b{bi}_{ok + 1:03d}"
                claims.append(_to_claim(item, cid, allowed))
                ok += 1
            except Exception as exc:                      # noqa: BLE001
                report.invalid_count += 1
                report.errors.append(f"第 {bi} 批有不合法的 Claim：{str(exc)[:60]}")

        report.batches_done += 1
        report.processed_evidence_ids.extend(e.evidence_id for e in batch)

    report.output_count = len(claims)
    return claims, report


def extract_from_json_file(path: str, query: str = "") -> tuple[list[Claim], ExtractReport]:
    """便捷入口：直接从 normalizer 导出的 JSON 读材料。"""
    import json
    from pathlib import Path

    from models.evidence import Evidence as Ev

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else data
    evs = [Ev(**{k: v for k, v in it.items() if k in Ev.model_fields}) for it in (items or [])]
    return extract_claims(evs, query)
