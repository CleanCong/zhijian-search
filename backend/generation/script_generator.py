"""Script Generator（B6）：KnowledgePackage → Script 的唯一入口。

对外函数：
- generate_script(package, depth) -> Script：生成单档
- generate_all_depths(package) -> dict[str, Script]：三档一起生成（B2-6 契约入口）

共同保证：
- 所有 claim_ids / evidence_ids 都能在 package 内解析
- highlight_terms 全部来自 package.glossary
- 时间轴字段是整数毫秒
- 幂等：同样的输入两次调用，场景数一致
- 降级：单档失败不影响其他档，回退到最小可用脚本

时间轴只调 Script.recalc_timeline()（后端唯一的真相来源），
本模块不自己推算 start_ms / end_ms。
"""

from __future__ import annotations

import hashlib
import logging

from models import KnowledgePackage, Script, Scene, Visual

from .depth_adapter import DEPTHS, plan_scenes
from .scene_generator import make_scene, prepare_playable_script

logger = logging.getLogger(__name__)


def _script_id(package_id: str, depth: str) -> str:
    """确定性 id：同样输入必得同样结果（幂等的一部分）。"""
    raw = f"{package_id}|{depth}"
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"sc_{suffix}"


def _fallback_script(package: KnowledgePackage, depth: str) -> Script:
    """降级脚本：生成失败时给出最小但**合法**的脚本，不让任务挂掉。

    合法性红线同样适用：有争议就必须有 comparison 帧，
    否则降级出来的脚本过不了 validate_script，等于白降级。
    """
    scenes: list[Scene] = [Scene(
        scene_id="scene_001",
        order=0,
        narration=f"关于「{package.query}」，暂时没有足够的讲解内容。",
        subtitle=package.query,
        visual=Visual(type="text", description="讲解暂不可用"),
        claim_ids=[],
        evidence_ids=[],
        highlight_terms=[],
    )]

    # 争议不能因为降级就被抹掉，且每条都要保留——不只第一条。
    for ct in package.controversies:
        left = ct.viewpoints[0].position if len(ct.viewpoints) > 0 else "观点一"
        right = ct.viewpoints[1].position if len(ct.viewpoints) > 1 else "观点二"
        scenes.append(Scene(
            scene_id=f"scene_{len(scenes) + 1:03d}",
            order=len(scenes),
            narration=f"这一点存在不同说法：{left}；另一方面，{right}。判断权在你。",
            subtitle=f"存在不同说法：{ct.title}",
            visual=Visual(type="comparison", description=f"争议：{ct.title}",
                          left=left, right=right),
            claim_ids=[cid for cid in ct.claim_ids if package.claim_by_id(cid)],
            evidence_ids=[],
            highlight_terms=[],
        ))

    script = Script(
        script_id=_script_id(package.package_id, depth),
        package_id=package.package_id,
        depth=depth if depth in DEPTHS else "beginner",  # type: ignore[arg-type]
        title=package.query,
        scenes=scenes,
        meta={"generator": "fallback", "reason": "scenes_generation_failed"},
    )
    # 降级帧的 evidence_ids 也要从知识包补齐，不能因为降级就丢溯源。
    return prepare_playable_script(script, package)


def generate_script(package: KnowledgePackage, depth: str = "beginner") -> Script:
    """从知识包生成一档讲解脚本。失败自动降级，不向外抛异常。"""
    if depth not in DEPTHS:
        depth = "beginner"

    try:
        plan = plan_scenes(package, depth)
        if not plan:
            logger.warning("深度 %s 未规划出任何场景，使用降级脚本", depth)
            return _fallback_script(package, depth)

        scenes: list[Scene] = []
        for i, spec in enumerate(plan):
            scene = make_scene(
                package=package,
                order=i,
                scene_id=spec["scene_id"],
                narration=spec["narration"],
                subtitle=spec["subtitle"],
                visual_type=spec["visual_type"],
                visual_description=spec["visual_description"],
                claim_ids=spec["claim_ids"],
                highlight_from=spec.get("highlight_from"),
                visual_left=spec.get("visual_left"),
                visual_right=spec.get("visual_right"),
            )
            scenes.append(scene)

        script = Script(
            script_id=_script_id(package.package_id, depth),
            package_id=package.package_id,
            depth=depth,  # type: ignore[arg-type]
            title=package.query,
            scenes=scenes,
            meta={
                "generator": "template",   # 当前无 LLM，用规则模板
                "depth": depth,
                "source": "same_package",  # 三档共用同一知识包，未重新检索
            },
        )
        # B2-7：统一收口为可播放 Scene（order + 溯源 + 时间轴）
        return prepare_playable_script(script, package)

    except Exception as exc:  # noqa: BLE001 - 降级优先，不让单档失败拖垮任务
        logger.warning("生成深度 %s 脚本失败，降级：%s", depth, exc)
        return _fallback_script(package, depth)


def validate_script(script: Script, package: KnowledgePackage) -> None:
    """校验脚本合法性。违反任一条直接抛错，便于测试与上线前自检。

    检查项：
    - order 连续且与列表顺序一致（调用模型自带的 assert_orders_valid）
    - end_ms > start_ms、整数毫秒
    - claim_ids / evidence_ids 全部能在包内解析
    - highlight_terms 全部来自 glossary
    - 每条有效争议（双方观点齐全）都要有一帧 comparison，不能只讲第一条
    """
    script.assert_orders_valid()

    valid_claims = {c.claim_id for c in package.claims}
    valid_ev = {e.evidence_id for e in package.evidence}
    valid_terms = {g.term for g in package.glossary}

    for scene in script.scenes:
        if not isinstance(scene.start_ms, int) or not isinstance(scene.end_ms, int):
            raise ValueError(f"{scene.scene_id}: 时间轴必须是整数毫秒")
        if scene.end_ms <= scene.start_ms:
            raise ValueError(
                f"{scene.scene_id}: end_ms({scene.end_ms}) 必须大于 start_ms({scene.start_ms})"
            )
        for cid in scene.claim_ids:
            if cid not in valid_claims:
                raise ValueError(f"{scene.scene_id}: claim_id {cid} 在知识包内不存在")
        for eid in scene.evidence_ids:
            if eid not in valid_ev:
                raise ValueError(f"{scene.scene_id}: evidence_id {eid} 在知识包内不存在")
        for term in scene.highlight_terms:
            if term not in valid_terms:
                raise ValueError(f"{scene.scene_id}: 高亮词 {term} 不在术语表中")

    # 每条有双方观点的争议都必须有独立的一帧，不能只取 controversies[0]。
    # 少于两方的争议无法构成对照，生成侧会跳过，这里也要放行。
    comparison_count = sum(1 for s in script.scenes if s.visual.type == "comparison")
    valid_controversies = sum(1 for c in package.controversies if len(c.viewpoints) >= 2)
    if comparison_count < valid_controversies:
        raise ValueError(
            f"知识包有 {valid_controversies} 条双方争议，脚本只有 "
            f"{comparison_count} 帧 comparison（争议被抹掉）"
        )


def generate_all_depths(
    package: KnowledgePackage,
    depths: tuple[str, ...] = DEPTHS,
) -> dict[str, Script]:
    """B2-6 契约入口：一份知识包 → 三档脚本。

    约束：
    - 三档共用**同一个 package 对象**，不重新检索 / 不重建知识包；
    - 只改讲法，不改 Claim 状态、Evidence 关系、争议结论；
    - 单档失败不影响其他档：每档独立 try，失败的那一档降级为合法最小脚本，
      其余档照常产出（连降级都失败的档跳过，不拖垮整批）；
    - 缓存键 = package_id + depth：由 script_id 的确定性派生 +
      存储层 scripts 表的 UNIQUE(package_id, depth) 共同保证。

    返回 dict 的键只含实际产出的深度（正常三档都在）。
    """
    result: dict[str, Script] = {}
    for raw_depth in depths:
        depth = raw_depth if raw_depth in DEPTHS else "beginner"
        try:
            script = generate_script(package, depth)
            validate_script(script, package)
        except Exception as exc:  # noqa: BLE001 - 单档隔离，不让一档拖垮其余
            logger.warning("深度 %s 生成并校验失败，尝试降级：%s", depth, exc)
            try:
                script = _fallback_script(package, depth)
                validate_script(script, package)
            except Exception as exc2:  # noqa: BLE001
                logger.error("深度 %s 连降级脚本都不可用，跳过该档：%s", depth, exc2)
                continue
        result[depth] = script
    return result
