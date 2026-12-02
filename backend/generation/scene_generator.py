"""Scene 构造：把知识包的素材转成播放器能渲染的一帧。

这一层只做「组装 / 收口」，不做「挑选」——挑哪些 claim 进哪一档由 depth_adapter 决定。
职责边界清楚，才不会出现「三档各自偷偷改内容」。

B2-7 对外入口：
- generate_scenes(script, package)：Script → 可播放 Scene 列表
- prepare_playable_script(script, package)：规范 order + 重算时间轴（幂等）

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


VISUAL_TYPES: tuple[str, ...] = (
    "illustration", "text", "diagram", "chart", "formula", "comparison",
)


def generate_scenes(script: Script, package: KnowledgePackage) -> list[Scene]:
    """B2-7：Script → 可播放 Scene 列表。

    只做「收口」，不改文案、不改 Claim 状态、不改争议结论：
    - claim_ids / evidence_ids 只保留包内真实存在的 id，悬空引用直接丢掉；
    - evidence_ids 从关系表反查补齐，不在前端推断 supports/refutes；
    - highlight_terms 只保留 glossary 里的词；已有为空时才从字幕补；
    - visual.type 经模型校验器收敛到六种枚举，未知值降为 text；
    - scene_id 缺失或重复时按列表位置确定性补全。

    **不计算时间轴**：start_ms / end_ms 原样保留，统一由
    prepare_playable_script() → Script.recalc_timeline() 负责。
    """
    valid_claims = {c.claim_id for c in package.claims}
    valid_ev = {e.evidence_id for e in package.evidence}
    valid_terms = {g.term for g in package.glossary}

    seen_ids: set[str] = set()
    scenes: list[Scene] = []

    for index, scene in enumerate(script.scenes):
        claim_ids = [cid for cid in scene.claim_ids if cid in valid_claims]

        # 已有 evidence 先保留（稳定顺序），再从 claim 反查补齐缺口。
        ev_ids: list[str] = []
        seen_ev: set[str] = set()
        for eid in scene.evidence_ids:
            if eid in valid_ev and eid not in seen_ev:
                seen_ev.add(eid)
                ev_ids.append(eid)
        for cid in claim_ids:
            for eid in evidence_ids_for_claim(package, cid):
                if eid not in seen_ev:
                    seen_ev.add(eid)
                    ev_ids.append(eid)

        # 已有高亮词保留；为空时才从字幕补，避免二次生成时语义漂移。
        terms: list[str] = []
        seen_terms: set[str] = set()
        for term in scene.highlight_terms:
            if term in valid_terms and term not in seen_terms:
                seen_terms.add(term)
                terms.append(term)
        if not terms:
            terms = highlight_terms_for(package, scene.subtitle)

        base_id = f"scene_{index + 1:03d}"
        scene_id = scene.scene_id if scene.scene_id and scene.scene_id not in seen_ids else base_id
        if scene_id in seen_ids:
            scene_id = f"{base_id}_{index}"
        seen_ids.add(scene_id)

        scenes.append(scene.model_copy(update={
            "scene_id": scene_id,
            "claim_ids": claim_ids,
            "evidence_ids": ev_ids,
            "highlight_terms": terms,
            # 重建 Visual 会重跑校验器：未知 visual.type 在这里降为 text。
            "visual": Visual(**scene.visual.model_dump()),
        }, deep=True))

    return scenes


def prepare_playable_script(script: Script, package: KnowledgePackage) -> Script:
    """Script → 播放器可直接消费的 Script（B2-7 契约入口）。

    - order 按列表顺序规范为 0 起连续唯一；
    - 时间轴只由 Script.recalc_timeline() 算，音频时长变了重调本函数即可；
    - 幂等：同一份输入重复调用，scene_id / order / 时间轴都不变；
    - 不排序、不改文案、不改深度、不改 claim/evidence 语义。
    """
    script.scenes = generate_scenes(script, package)
    script.normalize_order()
    script.assert_orders_valid()
    script.recalc_timeline()
    return script


def claim_by_id(package: KnowledgePackage, claim_id: str) -> Claim | None:
    """便捷查找，供 depth_adapter 组装文案用。"""
    return package.claim_by_id(claim_id)
