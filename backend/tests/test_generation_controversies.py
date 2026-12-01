"""多争议生成边界：每条争议都要有独立 comparison 帧，不能被抹掉。

B2-5/B2-6 收尾：此前 depth_adapter 与降级脚本都只取 controversies[0]，
真实包有 2 条争议时脚本只出 1 帧。这组测试锁住修复，防止回退。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from generation import generate_script, validate_script
from generation.script_generator import _fallback_script
from models import Claim, Controversy, KnowledgePackage, Viewpoint


def _claim(cid: str, text: str) -> Claim:
    return Claim(claim_id=cid, claim_text=text, evidence_status="disputed",
                 display_confidence="low", controversy=True)


def _controversy(idx: int) -> Controversy:
    return Controversy(
        controversy_id=f"ct_{idx}",
        title=f"争议{idx}",
        claim_ids=[f"c{idx}"],
        viewpoints=[
            Viewpoint(position=f"甲方{idx}", claim_ids=[f"c{idx}"]),
            Viewpoint(position=f"乙方{idx}", claim_ids=[f"c{idx}"]),
        ],
    )


@pytest.fixture
def two_ct_package() -> KnowledgePackage:
    return KnowledgePackage(
        package_id="kp_multi", query="多争议问题",
        claims=[_claim("c1", "说法一"), _claim("c2", "说法二")],
        controversies=[_controversy(1), _controversy(2)],
    ).finalize()


@pytest.mark.parametrize("depth", ["beginner", "advanced", "professional"])
def test_each_controversy_has_its_own_frame(two_ct_package, depth):
    script = generate_script(two_ct_package, depth)
    validate_script(script, two_ct_package)

    comps = [s for s in script.scenes if s.visual.type == "comparison"]
    assert len(comps) == 2, f"{depth} 档应出 2 帧争议对比，实际 {len(comps)}"
    # 两条争议的观点都要出现，不能只讲第一条
    joined = " ".join(s.narration + (s.visual.description or "") for s in comps)
    assert "甲方1" in joined and "乙方1" in joined
    assert "甲方2" in joined and "乙方2" in joined
    # 顺序与时间轴仍合法
    assert [s.order for s in script.scenes] == list(range(len(script.scenes)))
    assert all(s.end_ms > s.start_ms for s in script.scenes)


def test_fallback_also_keeps_every_controversy(two_ct_package):
    script = _fallback_script(two_ct_package, "beginner")
    validate_script(script, two_ct_package)
    comps = [s for s in script.scenes if s.visual.type == "comparison"]
    assert len(comps) == 2
    assert [s.order for s in script.scenes] == list(range(len(script.scenes)))


def test_validation_rejects_missing_controversy_frame(two_ct_package):
    """校验必须能拦住「只讲第一条争议」的脚本，否则红线没有守护。"""
    script = generate_script(two_ct_package, "beginner")
    script.scenes = [s for s in script.scenes
                     if not (s.visual.type == "comparison" and "争议2" in (s.visual.description or ""))]
    with pytest.raises(ValueError, match="争议被抹掉"):
        validate_script(script, two_ct_package)


def test_single_sided_controversy_is_skipped_without_breaking_others():
    """一条争议缺一方观点时跳过它，但不能影响其余正常争议。"""
    bad = Controversy(controversy_id="ct_bad", title="单边争议",
                      viewpoints=[Viewpoint(position="只有一方")])
    pkg = KnowledgePackage(
        package_id="kp_mixed", query="混合",
        claims=[_claim("c1", "说法一")],
        controversies=[bad, _controversy(1)],
    ).finalize()
    script = generate_script(pkg, "advanced")
    validate_script(script, pkg)
    comps = [s for s in script.scenes if s.visual.type == "comparison"]
    assert len(comps) == 1
    assert "甲方1" in comps[0].narration


def test_no_controversy_still_generates_valid_script():
    pkg = KnowledgePackage(
        package_id="kp_none", query="无争议", claims=[_claim("c1", "说法一")],
    ).finalize()
    script = generate_script(pkg, "beginner")
    validate_script(script, pkg)
    assert not any(s.visual.type == "comparison" for s in script.scenes)


def test_real_package_two_controversies_full_coverage():
    """真实样例：2 条争议、7 Claim，三档都要出 2 帧 comparison。"""
    path = Path(__file__).resolve().parents[2] / "data" / "samples" / "real_package.json"
    pkg = KnowledgePackage(**json.loads(path.read_text(encoding="utf-8")))
    assert len(pkg.controversies) == 2
    for depth in ("beginner", "advanced", "professional"):
        script = generate_script(pkg, depth)
        validate_script(script, pkg)
        comps = [s for s in script.scenes if s.visual.type == "comparison"]
        assert len(comps) == 2, f"真实包 {depth} 档应有 2 帧 comparison，实际 {len(comps)}"


def test_idempotent_with_multiple_controversies(two_ct_package):
    a = generate_script(two_ct_package, "professional")
    b = generate_script(two_ct_package, "professional")
    assert [s.scene_id for s in a.scenes] == [s.scene_id for s in b.scenes]
    assert [s.narration for s in a.scenes] == [s.narration for s in b.scenes]
    assert a.total_duration_ms == b.total_duration_ms
