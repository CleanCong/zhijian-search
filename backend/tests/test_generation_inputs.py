"""B2-5 九种必测输入：Script Generator 的合法性与边界守护。

任务书列明的九种输入（逐项命名，便于验收时对照）：

    1 supported
    2 partially_supported
    3 disputed
    4 insufficient
    5 多个 controversies
    6 缺字段
    7 空包
    8 非法 Claim·Evidence 引用
    9 非法 order

前四种状态的「措辞红线」由 test_script_redlines.py 逐档验证；本文件从
「输入 → 合法 Script」的角度把它们串成矩阵，并补齐后五种边界。
所有用例都要求 generate_script 产出能通过 validate_script 的脚本；
凡是校验该拦的，必须明确抛错，不能静默产出结构非法的 Script。
"""
from __future__ import annotations

import copy

import pytest

from generation import generate_script, validate_script
from generation.script_generator import _fallback_script
from models import (
    Claim,
    ClaimEvidence,
    Controversy,
    Evidence,
    KnowledgePackage,
    Viewpoint,
)

DEPTHS = ("beginner", "advanced", "professional")
STATUSES = ("supported", "partially_supported", "disputed", "insufficient")


def _claim(cid: str = "c1", text: str = "升力随速度的平方增长", status: str = "supported") -> Claim:
    return Claim(
        claim_id=cid,
        claim_text=text,
        evidence_status=status,  # type: ignore[arg-type]
        display_confidence="high" if status == "supported" else (
            "medium" if status == "partially_supported" else "low"
        ),  # type: ignore[arg-type]
    )


def _evidence(eid: str = "ev1") -> Evidence:
    return Evidence(
        evidence_id=eid,
        source_type="web",
        content="一段可核实的材料内容",
        content_type="web_snippet",
        source_name="示例网页",
        independence_key=eid,
    )


def _controversy(idx: int) -> Controversy:
    return Controversy(
        controversy_id=f"ct_{idx}",
        title=f"争议{idx}",
        claim_ids=[f"c{idx}"],
        viewpoints=[
            Viewpoint(position=f"甲方{idx}"),
            Viewpoint(position=f"乙方{idx}"),
        ],
    )


def _pkg(
    *,
    claims: list[Claim] | None = None,
    evidence: list[Evidence] | None = None,
    links: list[ClaimEvidence] | None = None,
    controversies: list[Controversy] | None = None,
    glossary: list | None = None,
    **extra,
) -> KnowledgePackage:
    return KnowledgePackage(
        package_id="kp_inputs",
        query="飞机为什么能飞",
        claims=claims if claims is not None else [],
        evidence=evidence if evidence is not None else [],
        claim_evidences=links if links is not None else [],
        controversies=controversies if controversies is not None else [],
        glossary=glossary if glossary is not None else [],
        **extra,
    )


def _assert_legal(script, package: KnowledgePackage) -> None:
    """所有必测输入共同的合法性底线。"""
    validate_script(script, package)
    assert [s.order for s in script.scenes] == list(range(len(script.scenes)))
    assert script.scenes, "至少要有一帧可播放内容"
    for scene in script.scenes:
        assert isinstance(scene.start_ms, int) and isinstance(scene.end_ms, int)
        assert scene.end_ms > scene.start_ms
        assert scene.visual.type in {
            "illustration", "text", "diagram", "chart", "formula", "comparison"
        }


# ---------------------------------------------------------------- 1–4
@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize("status", STATUSES)
def test_four_evidence_statuses_produce_valid_script(status, depth):
    """输入 1–4：四种证据状态都要生成合法脚本，且主张帧不丢。"""
    pkg = _pkg(claims=[_claim(status=status)])
    script = generate_script(pkg, depth)
    _assert_legal(script, pkg)

    frames = [s for s in script.scenes if "c1" in s.claim_ids]
    assert len(frames) == 1, f"{depth}/{status} 应有且仅有一帧讲 c1"


def test_four_statuses_covered_in_one_matrix():
    """验收用：一张表证明九种里的前四种全部被参数化覆盖。"""
    assert set(STATUSES) == {
        "supported", "partially_supported", "disputed", "insufficient"
    }
    for status in STATUSES:
        for depth in DEPTHS:
            script = generate_script(_pkg(claims=[_claim(status=status)]), depth)
            assert script.depth == depth
            assert script.package_id == "kp_inputs"


# ---------------------------------------------------------------- 5
def test_multiple_controversies_input():
    """输入 5：多条争议，每档都要有对应数量的 comparison 帧。"""
    pkg = _pkg(
        claims=[_claim("c1", "说法一"), _claim("c2", "说法二")],
        controversies=[_controversy(1), _controversy(2)],
    )
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        _assert_legal(script, pkg)
        comps = [s for s in script.scenes if s.visual.type == "comparison"]
        assert len(comps) == 2, f"{depth} 档应出 2 帧，实际 {len(comps)}"


# ---------------------------------------------------------------- 6
def test_missing_optional_fields_input():
    """输入 6：缺字段——Claim 只有必填的两项，包内无术语/类比/证据/未解问题。"""
    minimal = Claim(claim_id="c1", claim_text="最短主张")
    pkg = _pkg(claims=[minimal])
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        _assert_legal(script, pkg)
        assert all(s.highlight_terms == [] for s in script.scenes), "空术语表不能造出高亮词"
        assert script.scenes[0].narration, "开场帧不能是空文案"


def test_missing_claim_reference_fields_input():
    """缺字段的另一种：claim_ids 指向不存在的 Claim，生成侧必须过滤。"""
    pkg = _pkg(
        claims=[_claim()],
        controversies=[Controversy(
            controversy_id="ct_dangling", title="悬空引用争议",
            claim_ids=["c_not_exist"],
            viewpoints=[Viewpoint(position="甲方"), Viewpoint(position="乙方")],
        )],
    )
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        _assert_legal(script, pkg)
        for scene in script.scenes:
            assert "c_not_exist" not in scene.claim_ids


# ---------------------------------------------------------------- 7
def test_empty_package_input():
    """输入 7：空包——没有 Claim / Evidence / 争议，也要有可播放的合法脚本。"""
    pkg = _pkg()
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        _assert_legal(script, pkg)
        assert script.meta["generator"] in {"template", "fallback"}
        assert all(not s.claim_ids and not s.evidence_ids for s in script.scenes)


def test_empty_package_fallback_is_valid():
    """空包若走降级路径，降级脚本也必须自洽。"""
    pkg = _pkg()
    script = _fallback_script(pkg, "professional")
    _assert_legal(script, pkg)
    assert script.meta["generator"] == "fallback"
    assert script.script_id == generate_script(pkg, "professional").script_id, "降级 id 也应幂等"


# ---------------------------------------------------------------- 8
def test_illegal_claim_evidence_references_are_filtered():
    """输入 8（生成侧）：悬空 Claim/Evidence 引用不能进入脚本。"""
    pkg = _pkg(
        claims=[_claim()],
        evidence=[],                       # 包里没有任何证据
        links=[ClaimEvidence(claim_id="c1", evidence_id="ev_ghost")],
    )
    pkg.claims[0].evidence_ids = ["ev_ghost", "ev_orphan"]
    pkg.claims[0].origin_evidence_ids = ["ev_origin_ghost"]

    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        _assert_legal(script, pkg)
        for scene in script.scenes:
            assert set(scene.evidence_ids).isdisjoint(
                {"ev_ghost", "ev_orphan", "ev_origin_ghost"}
            ), "包内不存在的证据 id 不能被带进脚本"


@pytest.mark.parametrize("field,value,keyword", [
    ("claim_ids", "c_ghost", "claim_id"),
    ("evidence_ids", "ev_ghost", "evidence_id"),
    ("highlight_terms", "术语表里没有的词", "高亮词"),
])
def test_validation_rejects_injected_illegal_references(field, value, keyword):
    """输入 8（校验侧）：非法引用必须明确报错，不静默放行。"""
    pkg = _pkg(claims=[_claim()], evidence=[_evidence()])
    script = generate_script(pkg, "beginner")
    bad = copy.deepcopy(script)
    getattr(bad.scenes[0], field).append(value)
    with pytest.raises(ValueError, match=keyword):
        validate_script(bad, pkg)


# ---------------------------------------------------------------- 9
def test_illegal_order_is_rejected():
    """输入 9：order 重复 / 跳跃 / 不从 0 起，校验必须拦住。"""
    pkg = _pkg(
        claims=[_claim("c1", "说法一"), _claim("c2", "说法二")],
        evidence=[_evidence("ev1")],
    )
    script = generate_script(pkg, "advanced")
    assert len(script.scenes) >= 2

    # 重复：第 2 帧改成和第 1 帧一样
    dup = copy.deepcopy(script)
    dup.scenes[1].order = dup.scenes[0].order
    with pytest.raises(ValueError, match="order"):
        validate_script(dup, pkg)

    # 跳跃：步长 2
    gap = copy.deepcopy(script)
    for i, scene in enumerate(gap.scenes):
        scene.order = i * 2
    with pytest.raises(ValueError, match="order"):
        validate_script(gap, pkg)

    # 不从 0 起
    shifted = copy.deepcopy(script)
    for scene in shifted.scenes:
        scene.order += 1
    with pytest.raises(ValueError, match="order"):
        validate_script(shifted, pkg)


def test_generated_order_always_starts_at_zero_and_contiguous():
    """生成侧的 order 必须天然合法，不需要调用方再 normalize。"""
    pkg = _pkg(
        claims=[_claim("c1", "说法一"), _claim("c2", "说法二")],
        controversies=[_controversy(1)],
        unresolved_questions=["仍未解决的问题"],
    )
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        assert [s.order for s in script.scenes] == list(range(len(script.scenes)))
        assert script.scene_at(0) is script.scenes[0]


# ---------------------------------------------------------------- 收尾
def test_failed_plan_falls_back_to_a_legal_script(monkeypatch):
    """失败要明确降级，且降级产物同样过校验——不能产出结构非法的 Script。"""
    import generation.script_generator as sg

    def _boom(*_args, **_kwargs):
        raise RuntimeError("模拟规划失败")

    monkeypatch.setattr(sg, "plan_scenes", _boom)
    pkg = _pkg(claims=[_claim()], controversies=[_controversy(1)])
    script = sg.generate_script(pkg, "advanced")
    assert script.meta["generator"] == "fallback"
    _assert_legal(script, pkg)
    assert len([s for s in script.scenes if s.visual.type == "comparison"]) == 1


def test_finalized_package_passes_assert_ready_and_generates():
    """序列化往返后仍通过 assert_ready，且可用于 Script Generator。"""
    pkg = _pkg(claims=[_claim()], evidence=[_evidence()]).finalize()
    serialized = pkg.model_dump_json()
    assert "finalization_fingerprint" not in serialized
    restored = type(pkg).model_validate_json(serialized)
    restored.assert_ready()
    script = generate_script(restored, "professional")
    _assert_legal(script, restored)
    restored.evidence[0].content += "后续变更"
    with pytest.raises(RuntimeError, match="状态已过期"):
        restored.assert_ready()
