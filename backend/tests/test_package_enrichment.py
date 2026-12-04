import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from knowledge.package_enrichment import generate_package_enrichment
from models import Claim, ClaimEvidence, Evidence, KnowledgePackage


def package():
    claim = Claim(
        claim_id="cl_lift",
        claim_text="机翼上下表面的压力差能够产生升力",
        origin_evidence_ids=["ev_nasa"],
    )
    evidence = Evidence(
        evidence_id="ev_nasa",
        source_type="official",
        title="Lift Equation",
        url="https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/lift-equation/",
        content="Lift depends on air density, velocity, wing area, shape, and inclination.",
        content_type="web_snippet",
        independence_key="nasa-lift",
    )
    zhihu_evidence = Evidence(
        evidence_id="ev_zhihu",
        source_type="zhihu",
        title="机翼升力为什么会随迎角变化？",
        url="https://www.zhihu.com/question/123456/answer/789",
        content="迎角会改变机翼附近的气流方向。",
        content_type="answer_excerpt",
        source_question_id="123456",
        independence_key="zhihu-question-123456",
    )
    return KnowledgePackage(
        package_id="kp_test",
        query="机翼如何产生升力",
        claims=[claim],
        evidence=[evidence, zhihu_evidence],
        claim_evidences=[
            ClaimEvidence(claim_id="cl_lift", evidence_id="ev_nasa", relation="supports"),
            ClaimEvidence(claim_id="cl_lift", evidence_id="ev_zhihu", relation="supplements"),
        ],
    ).finalize()


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.usage = SimpleNamespace(calls=0)

    def chat_json(self, *args, **kwargs):
        # 生产签名是 chat_json(system, user, *, max_tokens=...)，前两个是位置参数。
        # 只收 **kwargs 会让调用直接 TypeError —— 假对象必须和真接口同形。
        self.usage.calls += 1
        return self.response


def response():
    return {
        "glossary": [{
            "term": "升力",
            "definition": "空气动力中垂直于来流方向的分力。",
            "claim_ids": ["cl_lift"],
            "evidence_ids": ["ev_nasa"],
        }],
        "analogy": {
            "title": "倾斜手掌迎风",
            "source_domain": "手掌与气流",
            "target_domain": "机翼升力",
            "explanation": "倾斜表面会改变气流方向并受到反作用力。",
            "mappings": [{"from": "倾斜手掌", "to": "带迎角机翼"}],
            "limitations": ["手掌模型不代表机翼三维流场。"],
            "claim_ids": ["cl_lift"],
            "evidence_ids": ["ev_nasa"],
        },
        "related_questions": [{
            "question": "迎角变化如何影响升力？",
            "reason": "可进一步探讨主张中的适用条件。",
            "claim_ids": ["cl_lift"],
            "evidence_ids": ["ev_nasa"],
        }],
    }


def test_generated_fields_are_grounded_and_zhihu_source_is_distinguished():
    pkg = package()
    analogy, glossary, questions, provenance, warnings, calls = generate_package_enrichment(
        pkg, FakeLLM(response())
    )

    assert calls == 1
    assert not warnings
    assert analogy and analogy.limitations
    assert analogy.related_claim_ids == ["cl_lift"]
    assert glossary[0].related_claim_ids == ["cl_lift"]
    assert {item.source for item in questions} == {"llm", "zhihu_discovery"}
    assert "ev_nasa" in questions[0].reason
    assert {item["kind"] for item in provenance} == {
        "glossary", "analogy", "related_question",
    }
    assert all(set(item["claim_ids"]) <= {"cl_lift"} for item in provenance)
    assert all(set(item["evidence_ids"]) <= {"ev_nasa", "ev_zhihu"} for item in provenance)


def test_untraceable_items_are_dropped_instead_of_fabricated():
    result = response()
    result["glossary"][0]["evidence_ids"] = ["outside-evidence"]
    result["analogy"]["limitations"] = []
    result["related_questions"][0]["claim_ids"] = ["outside-claim"]

    analogy, glossary, questions, provenance, warnings, _ = generate_package_enrichment(
        package(), FakeLLM(result)
    )

    assert analogy is None
    assert glossary == []
    assert len(questions) == 1
    assert questions[0].source == "zhihu_discovery"
    assert all(item["source"] == "zhihu_discovery" for item in provenance)
    assert len(warnings) == 2


def test_generation_failure_degrades_to_empty_fields():
    analogy, glossary, questions, provenance, warnings, _ = generate_package_enrichment(
        package(), FakeLLM(None)
    )

    assert analogy is None
    assert glossary == []
    assert questions == []
    assert provenance == []
    assert warnings


def test_no_accepted_claim_evidence_skips_generation():
    pkg = package()
    pkg.claim_evidences[0].review_status = "pending"
    pkg.claim_evidences[1].review_status = "pending"
    fake = FakeLLM(response())

    analogy, glossary, questions, provenance, warnings, calls = generate_package_enrichment(
        pkg, fake
    )

    assert (analogy, glossary, questions, provenance) == (None, [], [], [])
    assert warnings
    assert calls == fake.usage.calls == 0
