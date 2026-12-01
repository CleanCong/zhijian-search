"""B2-5 三条红线的措辞测试：证据状态不能被讲成确定事实。

此前 advanced 档对 disputed / partially_supported 一律用「从机制上看：…。」
的确定语气，等于把有争议的主张讲成定论。这组测试锁死修复：
所有档位对非 supported 状态都必须转述 + 标注，supported 才可用确定语气。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from generation import generate_script, validate_script
from generation.depth_adapter import _claim_narration
from models import Claim, Controversy, KnowledgePackage, Viewpoint

DEPTHS = ("beginner", "advanced", "professional")

# 状态 -> 必须出现的标注短语（与 STATUS_LABEL 对齐）
REQUIRED_LABEL = {
    "disputed": "存在不同说法",
    "partially_supported": "单一来源",
    "insufficient": "证据不足",
}
# 非确定状态绝不能出现的确定语气开头
CERTAIN_OPENERS = ("从机制上看：", "先看这一点：")


def _claim(status: str) -> Claim:
    return Claim(
        claim_id="c1",
        claim_text="飞行速度加倍时，升力增加为四倍",
        evidence_status=status,
        display_confidence="low" if status != "supported" else "high",
        scope="常规固定翼",
        qualifiers=["忽略黏性"],
    )


def _package(status: str) -> KnowledgePackage:
    # 不调 finalize()：它会依据 claim_evidences 重算 evidence_status，
    # 而本测试要精确控制状态来测措辞。生成器本身不依赖 finalize 标志。
    return KnowledgePackage(
        package_id="kp_redline", query="飞机为什么能飞",
        claims=[_claim(status)],
    )


@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize("status", ["disputed", "partially_supported", "insufficient"])
def test_non_certain_status_never_spoken_as_fact(depth, status):
    """核心红线：三档都不能把非 supported 状态讲成确定事实。"""
    pkg = _package(status)
    narration, subtitle = _claim_narration(pkg, "c1", depth)
    assert narration and subtitle
    assert REQUIRED_LABEL[status] in subtitle, f"{depth}/{status} 字幕缺状态标注"
    # 三档措辞不同：beginner「先不当成定论」/ advanced+「不能当成确定事实」，
    # 但都必须有转述语气与否定定论的限定。
    assert any(op in narration for op in ("有一种说法", "有研究提出")), \
        f"{depth}/{status} 旁白没有转述语气: {narration}"
    assert any(op in narration for op in ("不能当成确定事实", "先不当成定论")), \
        f"{depth}/{status} 旁白没有否定定论: {narration}"
    for opener in CERTAIN_OPENERS:
        assert opener not in narration, f"{depth}/{status} 用了确定语气: {narration}"


@pytest.mark.parametrize("depth", DEPTHS)
def test_supported_keeps_certain_tone(depth):
    """supported 是唯一可以用确定语气的状态，避免修复时误伤。"""
    pkg = _package("supported")
    narration, subtitle = _claim_narration(pkg, "c1", depth)
    # 状态标签只强制要求非确定状态；supported 在 beginner/advanced 原本就不带标签，
    # professional 才写「证据状态：多来源印证」。这里只校验语气没被误伤。
    assert "不能当成确定事实" not in narration
    assert "先不当成定论" not in narration
    assert any(op in narration for op in ("先看这一点：", "从机制上看：", "。证据状态："))


@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize("status", ["disputed", "partially_supported", "insufficient"])
def test_generated_script_carries_label_on_every_claim_frame(depth, status):
    """端到端：生成的脚本里，主张帧的旁白/字幕也必须带状态标注。"""
    pkg = _package(status)
    script = generate_script(pkg, depth)
    validate_script(script, pkg)
    claim_frames = [s for s in script.scenes if "c1" in s.claim_ids]
    assert len(claim_frames) == 1, f"{depth}/{status} 应有且仅有一帧讲 c1"
    frame = claim_frames[0]
    assert REQUIRED_LABEL[status] in frame.subtitle
    assert any(op in frame.narration for op in ("不能当成确定事实", "先不当成定论"))


def test_real_package_disputed_claims_labeled_in_all_depths():
    """真实包 2 条 disputed 主张，三档中只要出现就必须带标注。"""
    path = Path(__file__).resolve().parents[2] / "data" / "samples" / "real_package.json"
    pkg = KnowledgePackage(**json.loads(path.read_text(encoding="utf-8")))
    disputed = {c.claim_id for c in pkg.claims if c.evidence_status == "disputed"}
    assert disputed, "真实包应有 disputed 主张"
    for depth in DEPTHS:
        script = generate_script(pkg, depth)
        validate_script(script, pkg)
        seen = 0
        for scene in script.scenes:
            hit = disputed & set(scene.claim_ids)
            if hit:
                seen += 1
                assert "存在不同说法" in scene.subtitle, \
                    f"{depth} 的争议主张帧 {scene.scene_id} 缺标注: {scene.subtitle}"
        # beginner 可能只讲共识，不强求出现；但 advanced/professional 必须讲到
        if depth != "beginner":
            assert seen >= 1, f"{depth} 档没讲任何 disputed 主张，无法验证标注"
