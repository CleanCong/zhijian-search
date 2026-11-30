"""Claim 抽取与合并的测试。

不调真实模型：用假 client 返回构造好的 JSON，验证
预算控制、字段校验、合并规则这些「代码逻辑」。
模型本身的质量由 scripts/try_extract.py 人工评估。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, Evidence  # noqa: E402
from evidence.claim_extractor import MAX_CALLS, extract_claims  # noqa: E402
from evidence.claim_merger import dedupe_exact, merge_claims  # noqa: E402


def ev(i: int, text: str = "") -> Evidence:
    return Evidence(
        evidence_id=f"ev_{i:03d}", source_type="zhihu",
        content=text or f"第 {i} 条材料的正文内容，讲的是机翼如何产生升力。",
        content_type="answer_excerpt", independence_key=f"k{i}",
        title=f"材料 {i}",
    )


class FakeLLM:
    """返回预设 JSON 的假客户端。"""

    def __init__(self, payload, available=True):
        self.payload = payload
        self.available = available
        self.calls = 0

    def chat_json(self, **kwargs):
        self.calls += 1
        return self.payload


def ok_claim(**over):
    base = {
        "claim_text": "机翼通过上下表面压力差产生升力",
        "claim_type": "mechanism",
        "explanation": "来自材料",
        "topic": "飞机升力",
        "scope": None,
        "qualifiers": [],
        "origin_evidence_ids": ["ev_000"],
    }
    base.update(over)
    return base


# ---------------- 抽取 ----------------

def test_extract_basic():
    llm = FakeLLM({"claims": [ok_claim()]})
    claims, rep = extract_claims([ev(0)], "飞机为什么能飞", llm=llm)
    assert len(claims) == 1
    assert claims[0].claim_text.startswith("机翼")
    assert claims[0].origin_evidence_ids == ["ev_000"]
    assert rep.calls == 1
    assert rep.errors == []


def test_budget_two_calls_max():
    """容量 = 批大小 × 2 次。超出的材料不处理且要报告。"""
    llm = FakeLLM({"claims": [ok_claim()]})
    evs = [ev(i) for i in range(50)]
    claims, rep = extract_claims(evs, batch_size=15, llm=llm)
    assert rep.batches_planned == MAX_CALLS
    assert rep.calls == MAX_CALLS
    assert rep.dropped_materials == 20
    assert rep.budget_exhausted is True
    assert any("超过预算" in e for e in rep.errors)


def test_within_budget_not_truncated():
    llm = FakeLLM({"claims": [ok_claim()]})
    claims, rep = extract_claims([ev(i) for i in range(20)], batch_size=10, llm=llm)
    assert rep.batches_planned == 2
    assert rep.dropped_materials == 0
    assert rep.budget_exhausted is False


def test_invalid_claim_filtered():
    """超长 / 无来源 / 空文本都要被拦下，但不算整批失败。"""
    llm = FakeLLM({"claims": [
        ok_claim(),
        ok_claim(claim_text="很长的句子" * 30),          # 超 120 字
        ok_claim(origin_evidence_ids=["不存在的"]),       # 来源无效
        ok_claim(claim_text=""),                          # 空
    ]})
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert len(claims) == 1
    assert rep.invalid_count == 3


def test_origin_must_exist_in_batch():
    """模型编了一个不在本批材料里的来源，要被过滤。"""
    llm = FakeLLM({"claims": [ok_claim(origin_evidence_ids=["ev_999"])]})
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert claims == []
    assert rep.invalid_count == 1


def test_invalid_type_defaults_to_fact():
    llm = FakeLLM({"claims": [ok_claim(claim_type="bogus")]})
    claims, _ = extract_claims([ev(0)], llm=llm)
    assert claims[0].claim_type == "fact"


def test_scope_null_string_normalized():
    llm = FakeLLM({"claims": [ok_claim(scope="null", qualifiers=["忽略黏性"])]})
    claims, _ = extract_claims([ev(0)], llm=llm)
    assert claims[0].scope is None
    assert claims[0].qualifiers == ["忽略黏性"]


def test_llm_unavailable_returns_empty():
    llm = FakeLLM(None, available=False)
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert claims == []
    assert any("不可用" in e for e in rep.errors)


def test_unparseable_response_recorded():
    llm = FakeLLM(None)
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert claims == []
    assert rep.calls == 1
    assert any("无法解析" in e for e in rep.errors)


# ---------------- 合并 ----------------

def mk(cid, text, scope=None, quals=None, origins=None):
    return Claim(claim_id=cid, claim_text=text, scope=scope,
                 qualifiers=quals or [], origin_evidence_ids=origins or ["ev_000"])


def test_merge_identical():
    a = mk("c1", "机翼产生升力", origins=["ev_001"])
    b = mk("c2", "机翼产生升力。", origins=["ev_002"])     # 只差标点
    out, rep = merge_claims([a, b])
    assert len(out) == 1
    assert set(out[0].origin_evidence_ids) == {"ev_001", "ev_002"}
    assert rep.merged_groups == 1


def test_merge_substring():
    """字面包含且长度相近的才合并，保留更完整的表述。"""
    a = mk("c1", "升力与速度的平方成正比")
    b = mk("c2", "升力与速度的平方成正比关系")
    out, rep = merge_claims([a, b])
    assert len(out) == 1
    assert out[0].claim_text.endswith("关系")


def test_semantic_rewrite_not_merged():
    """**刻意的保守设计**：语义相同但字面不包含的，保留为两条。

    「机翼产生升力」和「升力来自机翼」是一个意思，
    但字符层面互不包含，任何相似度阈值都无法既合并它们、
    又区分「2000 元档差距不大」和「4000 元档差距不大」。

    既然分不开，就选择不合并 —— 界面上重复两次是难看，
    把两个不同价位段的结论合成一条是误导。
    """
    a = mk("c1", "机翼产生升力")
    b = mk("c2", "升力来自机翼")
    out, _ = merge_claims([a, b])
    assert len(out) == 2


def test_merge_rejects_far_length():
    """包含关系但长度差太多，不合并（多半是概括句吞掉细节句）。"""
    a = mk("c1", "升力")
    b = mk("c2", "升力与空气密度、速度平方、机翼面积都成正比")
    out, _ = merge_claims([a, b])
    assert len(out) == 2


def test_not_merge_when_scope_differs():
    """这是最关键的一条：限定不同绝不能合并。"""
    a = mk("c1", "差距不大", scope="2000 元档")
    b = mk("c2", "差距不大", scope="4000 元档")
    out, rep = merge_claims([a, b])
    assert len(out) == 2
    assert len(rep.skipped) == 1
    assert "限定不同" in rep.skipped[0]["reason"]


def test_not_merge_when_qualifiers_differ():
    a = mk("c1", "升力与速度平方成正比", quals=[])
    b = mk("c2", "升力与速度平方成正比", quals=["忽略压缩性"])
    out, _ = merge_claims([a, b])
    assert len(out) == 2


def test_not_merge_unrelated():
    a = mk("c1", "机翼产生升力")
    b = mk("c2", "起落架需要定期检查")
    out, _ = merge_claims([a, b])
    assert len(out) == 2


def test_merge_keeps_longer_explanation():
    a = mk("c1", "机翼产生升力")
    a.explanation = "短"
    b = mk("c2", "机翼产生升力")
    b.explanation = "这是一段更长的解释说明"
    out, _ = merge_claims([a, b])
    assert out[0].explanation.startswith("这是一段")


def test_merge_does_not_mutate_input():
    a = mk("c1", "机翼产生升力", origins=["ev_001"])
    b = mk("c2", "机翼产生升力", origins=["ev_002"])
    merge_claims([a, b])
    assert a.origin_evidence_ids == ["ev_001"]      # 入参不变


def test_dedupe_exact_only():
    a = mk("c1", "机翼产生升力")
    b = mk("c2", "机翼产生升力")
    c = mk("c3", "机翼产生升力，压力差")
    out, removed = dedupe_exact([a, b, c])
    assert len(out) == 2
    assert removed == 1


def test_empty_inputs():
    assert merge_claims([]) == ([], merge_claims([])[1])
    claims, rep = extract_claims([], llm=FakeLLM({}))
    assert claims == [] and rep.input_count == 0
