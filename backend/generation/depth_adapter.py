"""Depth Adapter：三档深度策略（B7）。

核心约束：**三档从同一份 KnowledgePackage 生成，不重新检索、不改知识包**。
换深度只重跑脚本生成，知识包原样不动。

三档区别（不是换语气，是取材和讲解深度真的不同）：
- beginner：先用类比起手，讲共识，争议用大白话点出，帧数少
- advanced：直接讲机制，引入术语，争议讲清双方依据，帧数中等
- professional：带限定条件与证据状态，争议保留反驳细节，帧数最多

无 LLM 时用规则模板生成旁白；有 LLM 时 script_generator 可选用模型润色，
但**字段结构由本模块决定**，模型只填空文案，改不了 claim/evidence 关系。
"""

from __future__ import annotations

from models import KnowledgePackage

from .scene_generator import claim_by_id

DEPTHS = ("beginner", "advanced", "professional")

# 证据状态的中文短语：三档共用，避免各档各自翻译造成语义漂移。
STATUS_LABEL = {
    "supported": "多来源印证",
    "partially_supported": "单一来源",
    "disputed": "存在不同说法",
    "insufficient": "证据不足",
}

# 只有 supported 可以用「从机制上看」这类确定语气。
# 其余状态一律走转述 + 标注分支，绝不讲成事实。
CERTAIN_STATUSES = {"supported"}


def _claim_text(package: KnowledgePackage, claim_id: str) -> str:
    claim = claim_by_id(package, claim_id)
    return claim.claim_text if claim else ""


def _opening(package: KnowledgePackage, depth: str) -> tuple[str, str]:
    """开场帧文案。三档起手方式不同。"""
    q = package.query
    analogy = package.analogy
    if depth == "beginner" and analogy and analogy.explanation:
        return (
            f"先想一个熟悉的画面：{analogy.explanation}",
            f"{q}——从身边的例子说起",
        )
    if depth == "advanced":
        return (
            f"我们来看：{q}。下面按目前的证据，一层层说清楚。",
            f"{q}",
        )
    return (
        f"问题：{q}。以下结论按证据强度分级呈现，争议保留。",
        f"{q} · 证据分级讲解",
    )


def _claim_narration(package: KnowledgePackage, claim_id: str, depth: str) -> tuple[str, str]:
    """一条主张的旁白/字幕。深度越高，越强调证据状态与限定条件。

    红线（三档一律适用，不能因「讲得顺」而破）：
    - disputed 只能讲成「有分歧的说法」，不能改成确定结论；
    - partially_supported / insufficient 不能说成事实，必须带限定；
    - 只有 supported 才用确定语气。

    深度只改变限定词的详略，不改变语义强度：
    beginner 用大白话点出，advanced 给出状态标签，professional 再加限定条件。
    """
    claim = claim_by_id(package, claim_id)
    if claim is None:
        return "", ""

    text = claim.claim_text
    status = STATUS_LABEL.get(claim.evidence_status, claim.evidence_status)
    certain = claim.evidence_status in CERTAIN_STATUSES

    if depth == "beginner":
        if certain:
            narration = f"先看这一点：{text}。"
            subtitle = text
        else:
            narration = f"这里有一种说法：{text}。不过它还有争议，先不当成定论。"
            subtitle = f"{text} · {status}"
    elif depth == "advanced":
        scope = f"（{claim.scope}）" if claim.scope else ""
        if certain:
            narration = f"从机制上看：{text}{scope}。"
            subtitle = f"{text}{scope}"
        else:
            narration = f"有一种说法认为：{text}{scope}。但证据状态是「{status}」，不能当成确定事实。"
            subtitle = f"{text}{scope} · {status}"
    else:
        quals = "、".join(claim.qualifiers) if claim.qualifiers else ""
        tail = f" 限定条件：{quals}。" if quals else ""
        if certain:
            narration = f"{text}。证据状态：{status}。{tail}"
        else:
            narration = f"有研究提出：{text}。证据状态：{status}，不能当成确定事实。{tail}"
        subtitle = f"{text} · {status}"
    return narration, subtitle


def _controversy_frame(
    controversy, depth: str  # Controversy，避免与 models 循环引用
) -> tuple[str, str, str, str] | None:
    """单条争议的帧文案：双方观点都保留，绝不抹平。返回 (旁白, 字幕, 左, 右)。

    少于两个观点无法构成对照（知识层本就不会生成这种争议），返回 None 跳过，
    但**不影响其他争议**——不能因为一条异常争议就抹掉其余争议。
    """
    if len(controversy.viewpoints) < 2:
        return None

    ct = controversy
    left = ct.viewpoints[0].position
    right = ct.viewpoints[1].position
    if depth == "beginner":
        narration = (
            f"这里有个分歧：一种说法是「{left}」，另一种说法是「{right}」。"
            "两种说法都保留，你可以自己判断。"
        )
    elif depth == "advanced":
        narration = (
            f"关于「{ct.title}」存在争议：{left}；另一方面，{right}。"
            "争议双方都有来源支撑，判断权交给你。"
        )
    else:
        narration = (
            f"争议点：{ct.title}。观点一：{left}；观点二：{right}。"
            "双方均有引用来源，此处不合并为单一结论。"
        )
    return narration, f"存在不同说法：{ct.title}", left, right


def plan_scenes(package: KnowledgePackage, depth: str) -> list[dict]:
    """产出该档的场景计划（纯数据，不构造 Scene 对象）。

    每一步只引用包内真实存在的 claim_id —— 换深度不改知识包。
    返回每帧的规格字典，供 script_generator 交给 scene_generator 组装。
    """
    if depth not in DEPTHS:
        depth = "beginner"

    plan: list[dict] = []
    opening_narr, opening_sub = _opening(package, depth)
    plan.append({
        "scene_id": "scene_001",
        "narration": opening_narr,
        "subtitle": opening_sub,
        "visual_type": "illustration" if depth == "beginner" else "text",
        "visual_description": "问题引入" if depth == "beginner" else "主题与证据说明",
        "claim_ids": [],
        "highlight_from": opening_sub,
    })

    # 取材：按深度决定讲几条、讲哪些
    claims = list(package.claims)
    if depth == "beginner":
        # 只讲共识，帧数少
        pool = [c for c in claims if c.claim_id in package.consensus] or claims[:1]
        chosen = pool[:2]
    elif depth == "advanced":
        # 机制优先，取前三
        mech = [c for c in claims if c.claim_type == "mechanism"]
        chosen = (mech + [c for c in claims if c not in mech])[:3]
    else:
        # 全量，逐条讲
        chosen = claims

    for claim in chosen:
        narr, sub = _claim_narration(package, claim.claim_id, depth)
        if not narr:
            continue
        plan.append({
            "scene_id": f"scene_{len(plan) + 1:03d}",
            "narration": narr,
            "subtitle": sub,
            "visual_type": "diagram" if claim.claim_type == "mechanism" else "text",
            "visual_description": f"{claim.topic or '主题'}：{claim.claim_text}",
            "claim_ids": [claim.claim_id],
            "highlight_from": claim.claim_text,
        })

    # 争议帧：每条争议都要有一帧，双方都在。
    # 不能只取第一条——多争议包里只讲一个分歧，等于替用户抹掉其余分歧。
    for ct in package.controversies:
        ct_frame = _controversy_frame(ct, depth)
        if not ct_frame:
            continue
        narr, sub, left, right = ct_frame
        plan.append({
            "scene_id": f"scene_{len(plan) + 1:03d}",
            "narration": narr,
            "subtitle": sub,
            "visual_type": "comparison",
            "visual_description": f"争议：{ct.title}",
            "claim_ids": [cid for cid in ct.claim_ids if package.claim_by_id(cid)],
            "highlight_from": ct.title,
            "visual_left": left,
            "visual_right": right,
        })

    # 收尾帧：未解问题保留，不假装已有定论
    if package.unresolved_questions:
        q = package.unresolved_questions[0]
        plan.append({
            "scene_id": f"scene_{len(plan) + 1:03d}",
            "narration": f"还没定论的地方：{q}。这里如实告诉你，不替你下结论。",
            "subtitle": f"未解：{q}",
            "visual_type": "text",
            "visual_description": "未解问题",
            "claim_ids": [],
            "highlight_from": q,
        })

    return plan
