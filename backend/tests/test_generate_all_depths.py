"""B2-6 Depth Adapter 契约入口：generate_all_depths()。

守护四条：
1. 契约签名存在，返回 dict[str, Script]，三档齐全
2. 三档共用同一个 KnowledgePackage，不重新检索、不改 Claim 状态 / 证据关系 / 争议结论
3. 单档失败不影响其他档（生成失败 → 降级；连降级失败 → 跳过该档）
4. 缓存键 package_id + depth 稳定：同包同档 script_id 确定、跨档不同
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import generation.script_generator as sg
from generation import generate_all_depths, generate_script, validate_script
from models import Claim, Controversy, KnowledgePackage, Viewpoint

DEPTHS = ("beginner", "advanced", "professional")


def _pkg() -> KnowledgePackage:
    return KnowledgePackage(
        package_id="kp_depth", query="飞机为什么能飞",
        claims=[
            Claim(claim_id="c1", claim_text="机翼使气流加速从而产生升力",
                  evidence_status="supported", display_confidence="high"),
            Claim(claim_id="c2", claim_text="升力一定大于重力",
                  evidence_status="disputed", display_confidence="low", controversy=True),
        ],
        controversies=[Controversy(
            controversy_id="ct1", title="升力与重力的关系",
            claim_ids=["c2"],
            viewpoints=[Viewpoint(position="升力大于重力"), Viewpoint(position="两者可以平衡")],
        )],
    )


def _snapshot(pkg: KnowledgePackage) -> dict:
    """知识包在生成过程中不该被改动的字段。"""
    return {
        "claims": [(c.claim_id, c.evidence_status, c.controversy) for c in pkg.claims],
        "relations": [(r.claim_id, r.evidence_id, r.relation) for r in pkg.claim_evidences],
        "controversies": [(c.controversy_id, c.title, [v.position for v in c.viewpoints])
                          for c in pkg.controversies],
    }


# ---------------------------------------------------------------- 契约入口
def test_generate_all_depths_returns_three_scripts():
    pkg = _pkg()
    scripts = generate_all_depths(pkg)
    assert set(scripts) == set(DEPTHS)
    for depth, script in scripts.items():
        assert script.depth == depth
        assert script.package_id == pkg.package_id
        validate_script(script, pkg)
        assert script.scenes


def test_three_depths_share_one_package_without_mutation():
    """三档只换讲法：Claim 状态 / 证据关系 / 争议结论原样不动。"""
    pkg = _pkg()
    before = _snapshot(pkg)
    scripts = generate_all_depths(pkg)
    assert _snapshot(pkg) == before

    # 讲法确实不同：整份脚本的文案三档各不相同
    # （无类比时 beginner/professional 开场白可能相同，不能只比首帧）
    full_text = {" ".join(s.narration for s in script.scenes) for script in scripts.values()}
    assert len(full_text) == 3


def test_no_retrieval_or_rebuild_triggered(monkeypatch):
    """生成三档只调用规划三次，不触发检索/抽取/匹配。"""
    calls: list[str] = []
    original = sg.plan_scenes

    def _counted(package, depth):
        calls.append(depth)
        return original(package, depth)

    monkeypatch.setattr(sg, "plan_scenes", _counted)
    generate_all_depths(_pkg())
    assert sorted(calls) == sorted(DEPTHS), f"规划调用异常：{calls}"


# ---------------------------------------------------------------- 单档隔离
def test_single_depth_failure_falls_back_without_affecting_others(monkeypatch):
    """advanced 生成失败 → 该档降级，其余两档仍是正常模板脚本。"""
    original = sg.generate_script

    def _flaky(package, depth="beginner"):
        if depth == "advanced":
            raise RuntimeError("模拟 advanced 生成崩溃")
        return original(package, depth)

    monkeypatch.setattr(sg, "generate_script", _flaky)
    pkg = _pkg()
    scripts = generate_all_depths(pkg)

    assert set(scripts) == set(DEPTHS)
    assert scripts["advanced"].meta["generator"] == "fallback"
    assert scripts["beginner"].meta["generator"] == "template"
    assert scripts["professional"].meta["generator"] == "template"
    for script in scripts.values():
        validate_script(script, pkg)


def test_depth_skipped_when_even_fallback_fails(monkeypatch):
    """连降级都失败的档跳过，其余档照样交付。"""
    monkeypatch.setattr(sg, "_fallback_script", lambda *_: (_ for _ in ()).throw(
        RuntimeError("模拟降级也失败")
    ))
    monkeypatch.setattr(sg, "generate_script", lambda *_: (_ for _ in ()).throw(
        RuntimeError("模拟生成失败")
    ))
    scripts = generate_all_depths(_pkg())
    assert scripts == {}, "三档全失败时返回空 dict，不抛异常拖垮调用方"


def test_partial_total_failure_keeps_healthy_depths(monkeypatch):
    """只有 professional 彻底失败时，beginner/advanced 仍正常。"""
    original = sg.generate_script
    fallback = sg._fallback_script

    def _flaky(package, depth="beginner"):
        if depth == "professional":
            raise RuntimeError("模拟 professional 崩溃")
        return original(package, depth)

    def _fallback(package, depth):
        if depth == "professional":
            raise RuntimeError("模拟 professional 降级失败")
        return fallback(package, depth)

    monkeypatch.setattr(sg, "generate_script", _flaky)
    monkeypatch.setattr(sg, "_fallback_script", _fallback)
    scripts = generate_all_depths(_pkg())
    assert set(scripts) == {"beginner", "advanced"}
    assert all(s.meta["generator"] == "template" for s in scripts.values())


# ---------------------------------------------------------------- 缓存键
def test_script_id_is_deterministic_per_package_and_depth():
    """package_id + depth → 稳定 script_id，跨档不同、重复调用一致。"""
    pkg = _pkg()
    first = generate_all_depths(pkg)
    second = generate_all_depths(pkg)
    for depth in DEPTHS:
        assert first[depth].script_id == second[depth].script_id
        assert [s.narration for s in first[depth].scenes] == [
            s.narration for s in second[depth].scenes
        ]
        assert first[depth].script_id.startswith("sc_")
    assert len({first[d].script_id for d in DEPTHS}) == 3


def test_same_script_id_across_reloaded_package():
    """缓存键只依赖 package_id + depth，与对象实例无关。"""
    pkg1 = _pkg()
    pkg2 = _pkg()
    assert generate_all_depths(pkg1)["advanced"].script_id == \
        generate_all_depths(pkg2)["advanced"].script_id


def test_invalid_depth_normalizes_to_beginner():
    """非法档位不产非法 Script，归一到 beginner。"""
    pkg = _pkg()
    scripts = generate_all_depths(pkg, ("bogus",))
    assert set(scripts) == {"beginner"}
    assert scripts["beginner"].depth == "beginner"


def test_real_package_all_depths():
    """真实包走契约入口：三档合法、2 帧争议对比都在。"""
    path = Path(__file__).resolve().parents[2] / "data" / "samples" / "real_package.json"
    pkg = KnowledgePackage(**json.loads(path.read_text(encoding="utf-8")))
    scripts = generate_all_depths(pkg)
    assert set(scripts) == set(DEPTHS)
    for script in scripts.values():
        validate_script(script, pkg)
        assert len([s for s in script.scenes if s.visual.type == "comparison"]) == 2
