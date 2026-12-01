"""Scene 构造：把知识包的素材转成播放器能渲染的一帧。

这一层只做「组装」，不做「挑选」——挑哪些 claim 进哪一档由 depth_adapter 决定。
职责边界清楚，才不会出现「三档各自偷偷改内容」。

守住的几条线（对应任务书第七节）：
- claim_ids / evidence_ids 只从 package 内取，保证能解析
- highlight_terms 只从 package.glossary 取
- visual.type 只用受约束的六种枚举
- 争议帧必须保留双方观点，不抹平
"""

from __future__ import annotations

from models import KnowledgePackage, Scene, Script, Visual
from models.claim import Claim


def evidence_ids_for_claim(package: KnowledgePackage, claim_id: str) -> list[str]:
    """取一条 claim 真正关联且包内存在的证据 id。

    关键：不能只读 claim.evidence_ids —— 当前 Mock/A 产出的包里这个冗余字段
    可能是空的，真相在 claim_evidences 关系表和 origin_evidence_ids 里。
    两处都收（与前端 getClaimEvidence 同一策略），否则来源面板点开是空的。

    过滤掉包里不存在的 id——悬空 id 会让前端点不开来源。
    """
    claim = package.claim_by_id(claim_id)
    if claim is None:
        return []

    valid = {e.evidence_id for e in package.evidence}
    # 关系表（accepted 的才采信，与 Claim 状态计算口径一致）
    from_relations = [
        r.evidence_id for r in package.claim_evidences
        if r.claim_id == claim_id and r.counts_toward_status
    ]
    candidates = from_relations + claim.evidence_ids + claim.origin_evidence_ids

    # 去重且保持顺序，幂等
    seen: set[str] = set()
    out: list[str] = []
    for eid in candidates:
        if eid in valid and eid not in seen:
            seen.add(eid)
            out.append(eid)
    return out


def highlight_terms_for(package: KnowledgePackage, text: str, limit: int = 2) -> list[str]:
    """从术语表里挑出出现在文本里的词。

    只返回 glossary 里真实存在的 term——前端点高亮要能查到解释。
    按 term 长度降序，避免「升力」先命中导致「空气升力」被拆开。
    """
    hits = [g.term for g in package.glossary if g.term and g.term in text]
    hits.sort(key=lambda t: (-len(t), t))
    return hits[:limit]


def make_scene(
    *,
    package: KnowledgePackage,
    order: int,
    scene_id: str,
    narration: str,
    subtitle: str,
    visual_type: str,
    visual_description: str,
    claim_ids: list[str],
    highlight_from: str | None = None,
    visual_left: str | None = None,
    visual_right: str | None = None,
) -> Scene:
    """构造一帧，自动补齐溯源字段与高亮词。

    evidence_ids 由 claim_ids 反查，不手写——保证「讲的内容」和「依据」
    对得上，且都能在包内解析。
    """
    valid_claims = {c.claim_id for c in package.claims}
    claims = [cid for cid in claim_ids if cid in valid_claims]

    ev_ids: list[str] = []
    seen: set[str] = set()
    for cid in claims:
        for eid in evidence_ids_for_claim(package, cid):
            if eid not in seen:
                seen.add(eid)
                ev_ids.append(eid)

    return Scene(
        scene_id=scene_id,
        order=order,                      # 显式设置，交给 Script 校验
        narration=narration,
        subtitle=subtitle,
        visual=Visual(
            type=visual_type,             # 未知类型由 Visual 校验器降级为 text
            description=visual_description,
            left=visual_left,
            right=visual_right,
        ),
        highlight_terms=highlight_terms_for(package, highlight_from or subtitle),
        claim_ids=claims,
        evidence_ids=ev_ids,
    )


def claim_by_id(package: KnowledgePackage, claim_id: str) -> Claim | None:
    """便捷查找，供 depth_adapter 组装文案用。"""
    return package.claim_by_id(claim_id)
