"""A1/A2/Matcher 集成验收。

单元测试保证每个模块自己是对的，这里保证它们拼起来数据关系仍然正确。

五个检查项：
  1. Extract → Merge → Match 能跑通
  2. 所有 ClaimEvidence.claim_id 都在最终 Claim 列表里
  3. id_map 映射正确（不指向不存在的 ID、不自映射、不循环）
  4. evidence_status 与关系数据一致
  5. 合并后 Claim ID 唯一
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, ClaimEvidence, Evidence, KnowledgePackage  # noqa: E402
from models.claim import evaluate_claim_evidence  # noqa: E402
from evidence import evidence_matcher
from evidence.evidence_matcher import match_evidence  # noqa: E402
from evidence.claim_extractor import extract_claims  # noqa: E402
from evidence.claim_merger import merge_claims  # noqa: E402


def ev(i: int, text: str = "") -> Evidence:
    return Evidence(
        evidence_id=f"ev_{i:03d}", source_type="zhihu",
        content=text or f"第 {i} 条材料，讲机翼上下压力差产生升力。",
        content_type="answer_excerpt", independence_key=f"k{i}",
        title=f"材料 {i}",
    )


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.available = True

    def chat_json(self, **kwargs):
        return self.payload


def claim_json(**over):
    base = {
        "claim_text": "机翼通过上下表面压力差产生升力",
        "claim_type": "mechanism",
        "origin_evidence_ids": ["ev_000"],
        "topic": "飞机升力",
    }
    base.update(over)
    return base


def patch_relations(monkeypatch, mapping):
    """mapping: {(claim_id, evidence_id): (relation, confidence)}"""
    def fake(pairs):
        out = []
        for claim, evidence in pairs:
            rel, conf = mapping.get((claim.claim_id, evidence.evidence_id), ("mentions", 0.5))
            out.append({
                "claim_id": claim.claim_id, "evidence_id": evidence.evidence_id,
                "relation": rel, "confidence": conf,
                "rationale": "测试构造", "evidence_quote": "原文片段",
            })
        return out, []
    monkeypatch.setattr(evidence_matcher, "classify_relations", fake)


# ---------------- 1. 端到端 ----------------

def test_pipeline_runs(monkeypatch):
    evidences = [ev(0), ev(1), ev(2)]
    llm = FakeLLM({"claims": [claim_json()]})

    claims, rep1 = extract_claims(evidences, "飞机为什么能飞", llm=llm)
    merged, rep2 = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, rep3 = evidence_matcher.match_evidence(merged, evidences, allow_llm=True)

    assert rep1.output_count == len(claims)
    assert len(merged) <= len(claims)
    assert rep3.candidate_count >= 0
    assert isinstance(rels, list)


# ---------------- 2. 引用完整性（硬约束） ----------------

def test_all_claim_evidence_ids_exist(monkeypatch):
    """ClaimEvidence.claim_id 必须都在最终 Claim 列表里。"""
    evidences = [ev(i) for i in range(4)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    final_ids = {c.claim_id for c in merged}
    dangling = [r for r in rels if r.claim_id not in final_ids]
    assert dangling == [], f"悬空引用：{[(r.claim_id, r.evidence_id) for r in dangling]}"


def test_all_evidence_ids_exist(monkeypatch):
    evidences = [ev(i) for i in range(4)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    ev_ids = {e.evidence_id for e in evidences}
    assert all(r.evidence_id in ev_ids for r in rels)


# ---------------- 3. id_map 正确性 ----------------

def test_id_map_multi_round():
    """a,b,c,d 全部同义 → 都映射到 a，无自映射、无循环。"""
    from evidence.claim_merger import merge_claims as m

    c1 = Claim(claim_id="a", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    c2 = Claim(claim_id="b", claim_text="机翼产生升力", origin_evidence_ids=["ev_001"])
    c3 = Claim(claim_id="c", claim_text="机翼产生升力", origin_evidence_ids=["ev_002"])
    c4 = Claim(claim_id="d", claim_text="机翼产生升力", origin_evidence_ids=["ev_003"])
    out, rep = m([c1, c2, c3, c4])

    assert len(out) == 1
    assert out[0].claim_id == "a"
    assert rep.id_map == {"b": "a", "c": "a", "d": "a"}
    # 保留项不需要映射
    assert "a" not in rep.id_map
    # 不指向不存在的 ID
    final_ids = {c.claim_id for c in out}
    assert all(v in final_ids for v in rep.id_map.values())
    # 无自映射、无循环
    for k, v in rep.id_map.items():
        assert k != v
        assert rep.id_map.get(v) != k


def test_merged_claim_ids_unique():
    a = Claim(claim_id="c1", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    b = Claim(claim_id="c2", claim_text="机翼产生升力", origin_evidence_ids=["ev_001"])
    c = Claim(claim_id="c3", claim_text="起落架需要检查", origin_evidence_ids=["ev_002"])
    out, _ = merge_claims([a, b, c])
    ids = [x.claim_id for x in out]
    assert len(ids) == len(set(ids))


def test_id_map_empty_when_no_duplicate():
    a = Claim(claim_id="c1", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    b = Claim(claim_id="c2", claim_text="起落架需要检查", origin_evidence_ids=["ev_001"])
    _, rep = merge_claims([a, b])
    assert rep.id_map == {}


# ---------------- 4. 状态与关系一致 ----------------

def test_status_matches_relations(monkeypatch):
    """finalize 算出的状态，必须和手工按关系推的一致。"""
    evidences = [ev(0), ev(1), ev(2)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)

    cid = merged[0].claim_id
    patch_relations(monkeypatch, {
        (cid, "ev_000"): ("supports", 0.95),
        (cid, "ev_001"): ("refutes", 0.9),
    })
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()

    # 手工复算一遍
    manual = evaluate_claim_evidence(merged[0], rels, {e.evidence_id: e for e in evidences})
    assert merged[0].evidence_status == manual["status"]
    assert merged[0].independent_source_count == manual["independent_support_count"]
    assert merged[0].refuting_source_count == manual["independent_refute_count"]


def test_refute_creates_disputed(monkeypatch):
    evidences = [ev(0), ev(1)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    cid = merged[0].claim_id
    patch_relations(monkeypatch, {
        (cid, "ev_000"): ("supports", 0.95),
        (cid, "ev_001"): ("refutes", 0.92),
    })
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert merged[0].evidence_status == "disputed"
    assert merged[0].display_confidence == "low"
    assert pkg.internal_conflicts == 0


def test_no_relations_means_insufficient(monkeypatch):
    evidences = [ev(0)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})          # 全部判 mentions
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert merged[0].evidence_status == "insufficient"


# ---------------- 5. 边界：合并后再匹配，引用不会断 ----------------

def test_merge_before_match_keeps_references(monkeypatch):
    """先合并再匹配是正确顺序，这里验证它确实不会断链。"""
    evidences = [ev(i) for i in range(3)]
    # 抽两条同义的，会被合并
    llm = FakeLLM({"claims": [claim_json(), claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    assert len(claims) == 2
    merged, rep = merge_claims(claims)
    assert len(merged) == 1
    assert rep.id_map                     # 确实合并了

    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)
    # 合并后的内容不应该出现在关系里
    assert all(r.claim_id not in rep.id_map for r in rels)


# ---------------- 预算截断与统计口径 ----------------

def test_relation_counts_exclude_pending(monkeypatch):
    """pending 的占位 mentions 不能算进 relation_counts。

    如果不排除，报告会显示「58 条仅提及」，而模型实际只判了 6 条 ——
    数字骗人，而且会让人误以为关系判断做得比实际多。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(10)]
    evidences = [ev(i, f"机翼压力差产生升力，第{i}条材料补充说明") for i in range(8)]

    patch_relations(monkeypatch, {})          # 全部 mentions, conf 0.5
    rels, rep = match_evidence(claims, evidences, top_n=8, max_pairs=12)

    assert rep.budget_truncated is True
    assert rep.candidate_pairs_deferred > 0
    # 核心断言：关系分布合计 = 实际分析的对数
    assert sum(rep.relation_counts.values()) == rep.candidate_pairs_analyzed
    # pending 记录仍然保留在 ClaimEvidence 里，只是不进统计
    assert rep.pending == rep.candidate_pairs_deferred
    assert all(r.confidence is None for r in rels if r.review_status == "pending")


def test_pending_not_counted_in_status(monkeypatch):
    """pending 关系不参与 Claim 状态计算。"""
    claims = [Claim(claim_id="c1", claim_text="机翼压力差产生升力",
                    origin_evidence_ids=["ev_000"])]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(3)]

    # 全部 pending（模型不可用场景）
    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8, allow_llm=False)
    pkg = KnowledgePackage(package_id="kp", query="q", claims=claims,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert claims[0].evidence_status == "insufficient"
    assert claims[0].independent_source_count == 0


# ---------------- pending 的数据结构不变量 ----------------

def test_pending_record_invariants(monkeypatch):
    """pending 记录必须满足：relation 是占位 mentions、confidence 为 None。

    为什么要在数据层也断言，而不只检查报表：
    报表等式只保证「统计没错」，但如果某处把 pending 的 relation 改成了
    supports，统计仍然对得上，语义却已经错了。两个层次都要守。

    已知技术债：relation 目前用 "mentions" 兼作占位值，
    将来应改为可空或 "unknown"，届时本条断言要同步更新。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(6)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(6)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8, max_pairs=6)

    pending = [r for r in rels if r.review_status == "pending"]
    assert pending, "本用例应当产生 pending 记录"

    for r in pending:
        assert r.relation == "mentions", "pending 占位值必须是 mentions"
        assert r.confidence is None, "pending 不应有置信度"
        assert r.rationale, "pending 必须写明未分析的原因"

    # 已判定的记录必须有置信度
    for r in rels:
        if r.review_status != "pending":
            assert r.confidence is not None


def test_relation_distribution_equation(monkeypatch):
    """可校验等式：关系分布合计 == 实际分析对数。

    只要 pending 占位混进分布，这条就红。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(8)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]
    patch_relations(monkeypatch, {})
    _, rep = match_evidence(claims, evidences, top_n=8, max_pairs=12)
    assert sum(rep.relation_counts.values()) == rep.candidate_pairs_analyzed
    assert rep.candidate_pairs_analyzed + rep.candidate_pairs_deferred == rep.candidate_pairs_total


# ---------------- Q1-a：预算分配的覆盖公平性 ----------------

def test_no_claim_starved_by_budget(monkeypatch):
    """20 条 Claim 争 36 对预算，不能有人一条都分不到。

    这是 Q1-a 的核心验收：按全局分数取前 36 对时，
    低分 Claim 会一条都没有 —— 而低分往往意味着表述不典型，
    恰恰可能是最有价值的新观点。
    """
    claims = [
        Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法，内容足够长以便匹配",
              origin_evidence_ids=["ev_000"])
        for i in range(20)
    ]
    evidences = [
        ev(i, f"机翼压力差产生升力，第{i}条材料补充说明")
        for i in range(10)
    ]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    # 预算没超
    assert rep.candidate_pairs_analyzed <= rep.candidate_pairs_total
    # 每条 Claim 都分到了
    assert rep.claims_without_analysis == [], \
        f"有 Claim 一条候选都没分析：{rep.claims_without_analysis}"
    assert all(v >= 1 for v in rep.per_claim_analyzed.values())


def test_base_quota_respected(monkeypatch):
    """每条 Claim 先拿 2 个，剩余才按分数分。"""
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力{i}，描述足够长",
                    origin_evidence_ids=["ev_000"]) for i in range(12)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    # 12 条 × 2 = 24 是基础配额，剩下的 12 对按分数分
    assert all(rep.per_claim_analyzed[c] >= 2 for c in rep.per_claim_analyzed)


def test_per_claim_deferred_recorded(monkeypatch):
    """被跳过的候选要按 Claim 记下来，否则 Trace 说不清谁没查。"""
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力{i}，描述足够长以便匹配",
                    origin_evidence_ids=["ev_000"]) for i in range(10)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    assert rep.budget_truncated is True
    total_deferred = sum(rep.per_claim_deferred.values())
    assert total_deferred == rep.candidate_pairs_deferred
    # analyzed + deferred == total
    assert rep.candidate_pairs_analyzed + rep.candidate_pairs_deferred == rep.candidate_pairs_total


def test_allow_llm_false_marks_all_unanalyzed(monkeypatch):
    """不启用模型时，所有 Claim 都要标成未分析，不能留空 dict。"""
    claims = [Claim(claim_id="c1", claim_text="机翼压力差产生升力，描述足够长",
                    origin_evidence_ids=["ev_000"])]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(5)]

    rels, rep = match_evidence(claims, evidences, allow_llm=False)
    assert rep.per_claim_analyzed == {"c1": 0}
    assert rep.claims_without_analysis == ["c1"]
