from evaluate_matcher import summarize_predictions
import evaluate_matcher
from evidence.candidate_retriever import Candidate


def test_evaluation_reports_all_labels_abstentions_and_errors():
    rows = [
        {"id": "a1", "gold_relation": "supports", "rationale": "direct"},
        {"id": "a2", "gold_relation": "no_relation", "rationale": "unrelated"},
    ]

    report = summarize_predictions(
        rows,
        {"a1": "supports", "a2": "mentions"},
        classifier_errors=["batch failed"],
    )

    assert report["sample_count"] == 2
    assert report["scored_count"] == 2
    assert report["accuracy"] == 0.5
    assert report["confusion_matrix"]["supports"]["supports"] == 1
    assert report["confusion_matrix"]["no_relation"]["mentions"] == 1
    assert report["errors"] == [{
        "id": "a2",
        "gold": "no_relation",
        "predicted": "mentions",
        "rationale": "unrelated",
    }]
    assert report["classifier_errors"] == ["batch failed"]


def test_missing_predictions_are_counted_as_abstentions():
    rows = [{"id": "a1", "gold_relation": "refutes"}]

    report = summarize_predictions(rows, {})

    assert report["abstain_count"] == 1
    assert report["confusion_matrix"]["refutes"]["abstain"] == 1
    assert report["errors"][0]["predicted"] == "abstain"


def test_evaluate_runs_retrieval_before_relation_classifier(monkeypatch):
    rows = [
        {
            "id": "a1",
            "category": "事实问题",
            "claim": "压力差产生升力",
            "evidence_id": "e1",
            "independence_key": "source-1",
            "gold_relation": "supports",
            "evidence_quote": "压力差产生升力",
            "rationale": "直接支持",
        },
        {
            "id": "a2",
            "category": "不应建立关系",
            "claim": "机翼产生升力",
            "evidence_id": "e2",
            "independence_key": "source-2",
            "gold_relation": "no_relation",
            "evidence_quote": "只描述柜门颜色",
            "rationale": "无关",
        },
    ]
    classifier_pairs = []

    def fake_retrieve(claims, evidences, **_kwargs):
        return [Candidate("a1", "e1", 0.9, [])]

    def fake_classify(pairs):
        classifier_pairs.extend(pairs)
        claim, evidence = pairs[0]
        return [{
            "claim_id": claim.claim_id,
            "evidence_id": evidence.evidence_id,
            "relation": "supports",
            "confidence": 0.92,
        }], []

    monkeypatch.setattr(evaluate_matcher, "retrieve_candidates", fake_retrieve)
    monkeypatch.setattr(evaluate_matcher, "classify_relations", fake_classify)

    report = evaluate_matcher.evaluate(rows)

    assert len(classifier_pairs) == 1
    assert classifier_pairs[0][0].claim_id == "a1"
    assert report["candidate_retrieval"]["recall"] == 1.0
    assert report["candidate_retrieval"]["not_retrieved_count"] == 1
    assert report["confusion_matrix"]["no_relation"]["not_retrieved"] == 1
