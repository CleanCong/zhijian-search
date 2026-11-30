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
    merged, mrep = merge_claims([])
    assert merged == []
    assert mrep.input_count == 0
    assert mrep.output_count == 0
    assert mrep.merge_events == 0

    claims, rep = extract_claims([], llm=FakeLLM({}))
    assert claims == []
    assert rep.input_count == 0
    assert rep.batches_planned == 0


# ---------------- 评审补充的 8 个回归测试 ----------------

def test_max_calls_cannot_exceed_hard_budget():
    """预算 2 次是项目级约束，调用方不能放大。"""
    llm = FakeLLM({"claims": [ok_claim()]})
    with pytest.raises(ValueError, match="max_calls"):
        extract_claims([ev(0)], max_calls=10, llm=llm)
    with pytest.raises(ValueError, match="max_calls"):
        extract_claims([ev(0)], max_calls=-1, llm=llm)


def test_batch_size_bounded():
    llm = FakeLLM({"claims": [ok_claim()]})
    with pytest.raises(ValueError, match="batch_size"):
        extract_claims([ev(0)], batch_size=0, llm=llm)
    with pytest.raises(ValueError, match="batch_size"):
        extract_claims([ev(0)], batch_size=999, llm=llm)


def test_dedupe_exact_keeps_different_scope():
    """dedupe_exact 也必须保护限定，不能只 edit merge_claims。"""
    a = mk("c1", "差距不大", scope="2000 元档")
    b = mk("c2", "差距不大", scope="4000 元档")
    out, removed = dedupe_exact([a, b])
    assert len(out) == 2
    assert removed == 0


def test_dedupe_exact_keeps_different_qualifiers():
    a = mk("c1", "升力与速度平方成正比", quals=["忽略压缩性"])
    b = mk("c2", "升力与速度平方成正比", quals=[])
    out, removed = dedupe_exact([a, b])
    assert len(out) == 2
    assert removed == 0


def test_claim_text_limit_matches_prompt():
    """Prompt 写 60 字，代码就必须按 60 字判，不能一个 60 一个 120。"""
    ok_len = "字" * 60
    over = "字" * 61
    llm = FakeLLM({"claims": [ok_claim(claim_text=ok_len), ok_claim(claim_text=over)]})
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert len(claims) == 1
    assert len(claims[0].claim_text) == 60
    assert rep.invalid_count == 1


def test_scope_whitespace_null_normalized():
    """' null ' 带空格也必须归一成 None，不能留成字符串。"""
    llm = FakeLLM({"claims": [ok_claim(scope=" null ", topic=" none ")]})
    claims, _ = extract_claims([ev(0)], llm=llm)
    assert claims[0].scope is None
    assert claims[0].topic is None


def test_merge_normalized_text_consistent():
    """合并后 claim_text 与 normalized_text 必须一致，不用外部传入的旧值。"""
    from models.claim import normalize_claim_text

    a = mk("c1", "升力与速度平方成正比")
    a.normalized_text = "被污染的值"          # 模拟外部传入不一致
    b = mk("c2", "升力与速度平方成正比关系")
    out, _ = merge_claims([a, b])
    assert out[0].claim_text.endswith("关系")
    assert out[0].normalized_text == normalize_claim_text(out[0].claim_text)


def test_extract_30_items_default_batch_size():
    """30 条材料按默认 20 条分批，恰好 2 次调用，不截断。"""
    llm = FakeLLM({"claims": [ok_claim()]})
    claims, rep = extract_claims([ev(i) for i in range(30)], llm=llm)
    assert rep.batches_planned == 2
    assert rep.calls == 2
    assert rep.dropped_materials == 0
    assert len(rep.processed_evidence_ids) == 30


def test_merge_three_claims_report_count():
    """三条合成一条：1 组、2 次合并事件，两个指标不能混。"""
    a, b, c = mk("c1", "机翼产生升力"), mk("c2", "机翼产生升力"), mk("c3", "机翼产生升力")
    out, rep = merge_claims([a, b, c])
    assert len(out) == 1
    assert rep.merged_groups == 1
    assert rep.merge_events == 2


def test_budget_records_evidence_ids():
    """超预算时要记具体 ID，不能只记数量 —— 否则查不出哪些渠道被牺牲。"""
    llm = FakeLLM({"claims": [ok_claim()]})
    evs = [ev(i) for i in range(50)]
    _, rep = extract_claims(evs, batch_size=15, llm=llm)
    assert len(rep.processed_evidence_ids) == 30
    assert len(rep.dropped_evidence_ids) == 20
    assert rep.dropped_evidence_ids[0] == "ev_030"


# ---------------- 第二轮评审补充 ----------------

def test_numeric_difference_not_merged():
    """小数点、负号必须保留 —— 2.5 和 25 是两个命题，-5℃ 和 5℃ 也是。"""
    cases = [
        ("速度为2.5m/s", "速度为25m/s"),
        ("温度为-5℃", "温度为5℃"),
        ("增长50%", "增长5%"),
    ]
    for i, (t1, t2) in enumerate(cases):
        a, b = mk(f"a{i}", t1), mk(f"b{i}", t2)
        out, _ = merge_claims([a, b])
        assert len(out) == 2, f"{t1} 与 {t2} 被错误合并"
        out2, removed = dedupe_exact([a, b])
        assert len(out2) == 2 and removed == 0, f"{t1} 与 {t2} 在 dedupe 中被错误合并"


def test_punctuation_still_normalized():
    """该删的标点还是要删，不能因为保留数字就把所有标点都留着。"""
    from models.claim import normalize_claim_text as n

    assert n("机翼产生升力。") == n("机翼产生升力")
    assert n("升力，与速度平方成正比") == n("升力与速度平方成正比")


def test_qualifiers_duplicates_consistent():
    """两个入口对重复 qualifiers 的判断必须一致。"""
    a = mk("c1", "升力与速度平方成正比", quals=["忽略压缩性", "忽略压缩性"])
    b = mk("c2", "升力与速度平方成正比", quals=["忽略压缩性"])
    out1, _ = merge_claims([a, b])
    out2, _ = dedupe_exact([a, b])
    assert len(out1) == 1
    assert len(out2) == 1


def test_normalized_text_uses_model_function():
    """merger 必须复用模型层的标准化，不能维护第二套。"""
    import evidence.claim_merger as m
    from models.claim import normalize_claim_text

    assert m._norm is normalize_claim_text, "merger 自己实现了 _norm，与模型层分叉了"


def test_llm_unavailable_processed_empty():
    """LLM 不可用时，processed 必须为空 —— 否则 Trace 虚报已分析。"""
    llm = FakeLLM(None, available=False)
    _, rep = extract_claims([ev(0), ev(1)], llm=llm)
    assert len(rep.selected_evidence_ids) == 2
    assert rep.processed_evidence_ids == []


def test_processed_matches_actual_batches():
    llm = FakeLLM({"claims": [ok_claim()]})
    _, rep = extract_claims([ev(i) for i in range(30)], llm=llm)
    assert len(rep.selected_evidence_ids) == 30
    assert len(rep.processed_evidence_ids) == 30


def test_non_string_qualifiers_rejected():
    """模型返回 {"condition": "低速"} 这种对象，不能 str() 后当限定条件。"""
    llm = FakeLLM({"claims": [ok_claim(qualifiers=[{"condition": "低速"}])]})
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert claims == []
    assert rep.invalid_count == 1


def test_non_string_scope_rejected():
    llm = FakeLLM({"claims": [ok_claim(scope={"range": "低速"})]})
    claims, rep = extract_claims([ev(0)], llm=llm)
    assert claims == []
    assert rep.invalid_count == 1


# ---------------- 第三轮：参数类型与 ID 映射 ----------------

def test_params_must_be_real_integers():
    """bool 是 int 子类，isinstance(True, int) 为真，必须用 type(x) is int 拦。"""
    llm = FakeLLM({"claims": [ok_claim()]})
    for kw in [{"max_calls": True}, {"max_calls": 1.5}, {"batch_size": 10.5}, {"batch_size": True}]:
        with pytest.raises(ValueError, match="必须是整数"):
            extract_claims([ev(0)], llm=llm, **kw)


def test_merge_report_has_id_map():
    """合并会删掉重复的 claim_id，id_map 记录映射关系。

    约定调用顺序是 extract → merge → match。
    如果顺序反了（先 match 后 merge），ClaimEvidence 会指向被删的 ID，
    这张表是唯一能救回来的东西。
    """
    a = mk("c1", "机翼产生升力")
    b = mk("c2", "机翼产生升力")
    c = mk("c3", "机翼产生升力")
    out, rep = merge_claims([a, b, c])
    assert len(out) == 1
    assert rep.id_map == {"c2": "c1", "c3": "c1"}


def test_id_map_empty_when_no_merge():
    a = mk("c1", "机翼产生升力")
    b = mk("c2", "起落架需要检查")
    _, rep = merge_claims([a, b])
    assert rep.id_map == {}
