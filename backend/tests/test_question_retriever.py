import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from knowledge.question_retriever import retrieve_for_question
from models import Claim, ClaimEvidence, Controversy, Evidence, KnowledgePackage, Viewpoint
from services.question_grounding import RetrievedContext
from services.question_service import PackageQuestionRetriever


def build_package():
    lift = Claim(
        claim_id="cl_lift",
        claim_text="机翼上下表面的压力差能够产生升力",
        origin_evidence_ids=["ev_support", "ev_supplement"],
    )
    unrelated = Claim(
        claim_id="cl_cloud",
        claim_text="云由大量微小水滴和冰晶组成",
        origin_evidence_ids=["ev_cloud"],
    )
    evidences = [
        Evidence(evidence_id="ev_support", source_type="web",
                 content="压力差形成向上的升力", content_type="web_snippet",
                 independence_key="source-1"),
        Evidence(evidence_id="ev_refute", source_type="web",
                 content="该解释不能涵盖所有飞行条件", content_type="web_snippet",
                 independence_key="source-2"),
        Evidence(evidence_id="ev_supplement", source_type="web",
                 content="迎角和速度也影响升力大小", content_type="web_snippet",
                 independence_key="source-3"),
        Evidence(evidence_id="ev_mention", source_type="web",
                 content="升力是航空领域的重要概念", content_type="web_snippet",
                 independence_key="source-4"),
        Evidence(evidence_id="ev_cloud", source_type="web",
                 content="云由水滴和冰晶组成", content_type="web_snippet",
                 independence_key="source-5"),
    ]
    relations = [
        ClaimEvidence(claim_id="cl_lift", evidence_id="ev_support", relation="supports"),
        ClaimEvidence(claim_id="cl_lift", evidence_id="ev_refute", relation="refutes"),
        ClaimEvidence(claim_id="cl_lift", evidence_id="ev_supplement", relation="supplements"),
        ClaimEvidence(claim_id="cl_lift", evidence_id="ev_mention", relation="mentions"),
        ClaimEvidence(claim_id="cl_cloud", evidence_id="ev_cloud", relation="supports"),
    ]
    controversy = Controversy(
        controversy_id="ct_lift",
        title="升力解释的范围",
        description="材料对该解释能否覆盖全部条件存在不同观点。",
        claim_ids=["cl_lift"],
        evidence_ids=["ev_support", "ev_refute"],
        viewpoints=[
            Viewpoint(position="压力差有解释力", claim_ids=["cl_lift"],
                      evidence_ids=["ev_support"]),
            Viewpoint(position="并非唯一完整解释", claim_ids=["cl_lift"],
                      evidence_ids=["ev_refute"]),
        ],
    )
    return KnowledgePackage(
        package_id="kp_test",
        query="机翼升力",
        claims=[lift, unrelated],
        evidence=evidences,
        claim_evidences=relations,
        controversies=[controversy],
    ).finalize()


def test_retrieval_returns_package_claims_all_linked_relations_and_controversies():
    pkg = build_package()
    ctx = retrieve_for_question(pkg, "机翼压力差如何产生升力")

    assert ctx.claims
    assert {claim.claim_id for claim in ctx.claims} == {"cl_lift"}
    assert {item.evidence_id for item in ctx.evidence} == {
        "ev_support", "ev_refute", "ev_supplement", "ev_mention",
    }
    assert [item.controversy_id for item in ctx.controversies] == ["ct_lift"]
    returned_claim_ids = {claim.claim_id for claim in ctx.claims}
    returned_evidence_ids = {item.evidence_id for item in ctx.evidence}
    assert returned_claim_ids <= {claim.claim_id for claim in pkg.claims}
    assert returned_evidence_ids <= {item.evidence_id for item in pkg.evidence}
    assert {
        relation.relation for relation in pkg.claim_evidences
        if relation.claim_id in returned_claim_ids
        and relation.evidence_id in returned_evidence_ids
    } == {"supports", "refutes", "supplements", "mentions"}


def test_no_package_match_returns_empty_context():
    ctx = retrieve_for_question(build_package(), "量子纠缠与黑洞蒸发")

    assert ctx.claims == []
    assert ctx.evidence == []
    assert ctx.controversies == []


def test_stopword_only_and_single_character_questions_return_empty_context():
    package = build_package()

    for question in ("为什么可以如何什么", "月"):
        ctx = retrieve_for_question(package, question)

        assert ctx.claims == []
        assert ctx.evidence == []
        assert ctx.controversies == []


def test_retrieval_requires_minimum_overlap_and_score():
    evidence = Evidence(
        evidence_id="ev_threshold",
        source_type="web",
        content="甲乙 丁戊 己庚",
        content_type="web_snippet",
    )
    package = KnowledgePackage(
        package_id="kp_threshold",
        query="",
        claims=[Claim(claim_id="cl_threshold", claim_text=evidence.content)],
        evidence=[evidence],
        claim_evidences=[
            ClaimEvidence(
                claim_id="cl_threshold",
                evidence_id="ev_threshold",
                relation="supports",
            )
        ],
    )

    below_threshold = retrieve_for_question(package, "甲乙丙丁戊己庚辛")
    at_threshold = retrieve_for_question(package, "甲乙丙丁戊己庚")

    assert below_threshold.evidence == []
    assert at_threshold.evidence == [evidence]


def test_tied_claims_prioritize_valid_support_without_admitting_irrelevant_claims():
    question = "天空为什么是蓝色"
    relevant_claims = [
        Claim(
            claim_id=f"cl_a_{index:02}",
            claim_text=question,
            evidence_status="supported",
        )
        for index in range(8)
    ]
    critical_claim = Claim(
        claim_id="cl_z_critical",
        claim_text=question,
        evidence_status="supported",
    )
    unrelated_claim = Claim(
        claim_id="cl_zz_unrelated",
        claim_text="海水为什么是咸的",
        evidence_status="supported",
    )
    evidences = [
        Evidence(
            evidence_id="ev_valid_support",
            source_type="web",
            content="瑞利散射使晴朗天空呈现蓝色",
            content_type="web_snippet",
        ),
        Evidence(
            evidence_id="ev_pending_support",
            source_type="web",
            content="未采纳的候选关系",
            content_type="web_snippet",
        ),
        Evidence(
            evidence_id="ev_unrelated_support",
            source_type="web",
            content=question,
            content_type="web_snippet",
        ),
    ]
    relations = [
        ClaimEvidence(
            claim_id=claim.claim_id,
            evidence_id="ev_pending_support",
            relation="supports",
            review_status="pending",
        )
        for claim in relevant_claims
    ]
    relations.extend([
        ClaimEvidence(
            claim_id=critical_claim.claim_id,
            evidence_id="ev_valid_support",
            relation="supports",
            review_status="accepted",
        ),
        ClaimEvidence(
            claim_id=unrelated_claim.claim_id,
            evidence_id="ev_unrelated_support",
            relation="supports",
            review_status="accepted",
        ),
    ])
    package = KnowledgePackage(
        package_id="kp_tied_claims",
        query=question,
        claims=[*relevant_claims, critical_claim, unrelated_claim],
        evidence=evidences,
        claim_evidences=relations,
    )

    context = retrieve_for_question(package, question)
    returned_ids = {claim.claim_id for claim in context.claims}

    assert len(context.claims) == 8
    assert critical_claim.claim_id in returned_ids
    assert unrelated_claim.claim_id not in returned_ids
    assert "ev_valid_support" in {item.evidence_id for item in context.evidence}


def test_api_retriever_delegates_to_package_only_search():
    pkg = build_package()
    ctx = PackageQuestionRetriever().retrieve(pkg, "机翼升力压力差")

    assert ctx.claims
    assert all(claim in pkg.claims for claim in ctx.claims)
    assert all(evidence in pkg.evidence for evidence in ctx.evidence)
    assert all(item in pkg.controversies for item in ctx.controversies)


def test_api_retriever_filters_foreign_ids(monkeypatch):
    pkg = build_package()
    outside_claim = Claim(claim_id="outside-claim", claim_text="外部主张")
    outside_evidence = Evidence(
        evidence_id="outside-evidence", source_type="web",
        content="外部材料", content_type="web_snippet",
    )
    outside_controversy = Controversy(
        controversy_id="outside-controversy",
        title="外部争议",
        claim_ids=["outside-claim"],
        evidence_ids=["outside-evidence"],
    )
    monkeypatch.setattr(
        "services.question_service.retrieve_for_question",
        lambda package, question: RetrievedContext(
            claims=[outside_claim],
            evidence=[outside_evidence],
            controversies=[outside_controversy],
        ),
    )

    ctx = PackageQuestionRetriever().retrieve(pkg, "机翼升力")

    assert ctx.claims == []
    assert ctx.evidence == []
    assert ctx.controversies == []
