"""B2-7 Scene Generator：Script → 可播放 Scene。

守护七条：
1. claim_ids / evidence_ids 只保留包内真实 id，且从关系表补齐
2. order 从 0 起连续唯一，与时间轴分开管理
3. visual.type 收敛到六种枚举
4. 时间轴由 Script.recalc_timeline() 算，音频时长变化后重算生效
5. 幂等：同一 Script 重复收口结果不变
6. 不改文案、不改 Claim 状态 / 证据关系
7. 降级路径也保留溯源
"""
from __future__ import annotations

import generation.script_generator as sg
from generation import (
    generate_scenes,
    generate_script,
    prepare_playable_script,
    validate_script,
)
from generation.scene_generator import VISUAL_TYPES
from models import (
    Claim,
    ClaimEvidence,
    Controversy,
    Evidence,
    GlossaryItem,
    KnowledgePackage,
    Scene,
    Script,
    Visual,
    Viewpoint,
)


def _package() -> KnowledgePackage:
    return KnowledgePackage(
        package_id="kp_scene",
        query="飞机为什么能飞",
        claims=[
            Claim(
                claim_id="c1",
                claim_text="机翼使气流加速从而产生升力",
                evidence_status="supported",
                display_confidence="high",
                claim_type="mechanism",
                qualifiers=["巡航状态"],
            ),
            Claim(
                claim_id="c2",
                claim_text="升力一定大于重力",
                evidence_status="disputed",
                display_confidence="low",
                controversy=True,
            ),
        ],
        evidence=[
            Evidence(
                evidence_id="e1",
                source_type="zhihu",
                content="气流加速产生压力差",
                content_type="answer_excerpt",
                independence_key="src_1",
            ),
            Evidence(
                evidence_id="e2",
                source_type="web",
                content="巡航时升力与重力平衡",
                content_type="web_snippet",
                independence_key="src_2",
            ),
        ],
        claim_evidences=[
            ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports",
                          review_status="accepted"),
            ClaimEvidence(claim_id="c2", evidence_id="e2", relation="refutes",
                          review_status="accepted"),
            # pending 不该被当成真实证据挂到 Scene 上
            ClaimEvidence(claim_id="c1", evidence_id="e2", relation="mentions",
                          review_status="pending"),
        ],
        glossary=[GlossaryItem(term="升力", definition="气流产生的向上作用力")],
        controversies=[Controversy(
            controversy_id="ct1",
            title="升力与重力的关系",
            claim_ids=["c2"],
            viewpoints=[Viewpoint(position="升力大于重力"), Viewpoint(position="两者可以平衡")],
        )],
    )


def _script(*scenes: Scene) -> Script:
    return Script(script_id="sc_test", package_id="kp_scene", scenes=list(scenes))


def _scene(**kwargs) -> Scene:
    base = dict(
        scene_id="scene_001",
        order=0,
        narration="讲解一段文字",
        subtitle="升力来自气流加速",
        visual=Visual(type="text"),
        claim_ids=[],
        evidence_ids=[],
        highlight_terms=[],
    )
    base.update(kwargs)
    return Scene(**base)


# ---------------------------------------------------------------- 溯源收口

def test_generate_scenes_rebuilds_evidence_from_accepted_relation():
    pkg = _package()
    script = _script(_scene(claim_ids=["c1"], evidence_ids=[]))
    scenes = generate_scenes(script, pkg)

    assert scenes[0].claim_ids == ["c1"]
    # e2 是 pending 关系，不能被当成这条 Claim 的证据
    assert scenes[0].evidence_ids == ["e1"]


def test_generate_scenes_keeps_existing_valid_evidence_and_appends_missing():
    pkg = _package()
    script = _script(_scene(claim_ids=["c1"], evidence_ids=["e2"]))
    scenes = generate_scenes(script, pkg)

    # 已有且包内存在的 e2 保留，再从关系表补 e1；顺序稳定。
    assert scenes[0].evidence_ids == ["e2", "e1"]


def test_generate_scenes_drops_dangling_claims_evidence_and_terms():
    pkg = _package()
    script = _script(_scene(
        claim_ids=["c1", "missing_claim"],
        evidence_ids=["e1", "missing_ev"],
        highlight_terms=["升力", "瞎编的词"],
    ))
    scenes = generate_scenes(script, pkg)

    assert scenes[0].claim_ids == ["c1"]
    assert scenes[0].evidence_ids == ["e1"]
    assert scenes[0].highlight_terms == ["升力"]


def test_generate_scenes_fills_highlight_from_subtitle_when_empty():
    pkg = _package()
    script = _script(_scene(highlight_terms=[]))
    scenes = generate_scenes(script, pkg)
    assert scenes[0].highlight_terms == ["升力"]


# ---------------------------------------------------------------- Visual / id / order

def test_visual_types_are_constrained_to_six_enum_values():
    pkg = _package()
    for visual_type in VISUAL_TYPES:
        script = _script(_scene(visual=Visual(type=visual_type)))
        assert generate_scenes(script, pkg)[0].visual.type == visual_type

    # 直接改字段绕过构造校验后，收口阶段仍要降级为 text。
    script = _script(_scene())
    script.scenes[0].visual.type = "video"  # type: ignore[assignment]
    assert generate_scenes(script, pkg)[0].visual.type == "text"


def test_prepare_fixes_duplicate_scene_ids_and_normalizes_order():
    pkg = _package()
    script = _script(
        _scene(scene_id="dup", order=5),
        _scene(scene_id="dup", order=9),
    )
    prepared = prepare_playable_script(script, pkg)

    assert [s.scene_id for s in prepared.scenes] == ["dup", "scene_002"]
    assert [s.order for s in prepared.scenes] == [0, 1]
    prepared.assert_orders_valid()


# ---------------------------------------------------------------- 时间轴 / 音频

def test_prepare_recalculates_timeline_and_separates_it_from_order():
    pkg = _package()
    script = _script(_scene(order=0), _scene(order=1, scene_id="scene_002"))
    prepared = prepare_playable_script(script, pkg)

    assert prepared.scenes[0].start_ms == 0
    assert prepared.scenes[1].start_ms == prepared.scenes[0].end_ms
    assert prepared.total_duration_ms == prepared.scenes[-1].end_ms
    assert [s.order for s in prepared.scenes] == [0, 1]

    # 音频实测时长变化后重算：时间跟着变，order 不动。
    prepared.scenes[0].audio_duration_ms = 5000
    prepare_playable_script(prepared, pkg)
    assert prepared.scenes[0].duration_ms == 5000
    assert prepared.scenes[1].start_ms == 5000
    assert [s.order for s in prepared.scenes] == [0, 1]


def test_prepare_is_idempotent():
    pkg = _package()
    script = _script(
        _scene(claim_ids=["c1"]),
        _scene(scene_id="scene_002", order=1, claim_ids=["c2"]),
    )
    first = prepare_playable_script(script, pkg).model_dump_json()
    second = prepare_playable_script(script, pkg).model_dump_json()
    assert first == second


# ---------------------------------------------------------------- 与生成器集成

def test_generate_script_output_is_already_playable():
    pkg = _package()
    for depth in ("beginner", "advanced", "professional"):
        script = generate_script(pkg, depth)
        validate_script(script, pkg)
        assert [s.order for s in script.scenes] == list(range(len(script.scenes)))
        assert script.scenes[0].start_ms == 0
        assert script.total_duration_ms == script.scenes[-1].end_ms
        for scene in script.scenes:
            assert scene.visual.type in VISUAL_TYPES
            for cid in scene.claim_ids:
                assert set(scene.evidence_ids) >= set(
                    generate_scenes(_script(_scene(claim_ids=[cid])), pkg)[0].evidence_ids
                )


def test_fallback_script_keeps_evidence_ids_for_controversy_claims():
    pkg = _package()
    script = sg._fallback_script(pkg, "advanced")
    validate_script(script, pkg)

    controversy_scenes = [s for s in script.scenes if s.visual.type == "comparison"]
    assert controversy_scenes
    assert controversy_scenes[0].claim_ids == ["c2"]
    assert "e2" in controversy_scenes[0].evidence_ids


def test_prepare_does_not_mutate_package_or_narration():
    pkg = _package()
    script = _script(_scene(claim_ids=["c1"], narration="原文不改"))
    before_claims = [(c.claim_id, c.evidence_status) for c in pkg.claims]
    before_relations = [(r.claim_id, r.evidence_id, r.relation) for r in pkg.claim_evidences]

    prepare_playable_script(script, pkg)

    assert script.scenes[0].narration == "原文不改"
    assert [(c.claim_id, c.evidence_status) for c in pkg.claims] == before_claims
    assert [(r.claim_id, r.evidence_id, r.relation) for r in pkg.claim_evidences] == before_relations
