#!/usr/bin/env python3
"""Run relation-classifier predictions against the M1 hand-labeled pairs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from evidence.candidate_retriever import retrieve_candidates
from evidence.evidence_matcher import VALID_RELATIONS, _decide_status
from evidence.relation_classifier import classify_relations
from models import Claim, Evidence

LABELS = ("supports", "refutes", "supplements", "mentions", "no_relation")
PREDICTION_LABELS = (*LABELS, "not_retrieved", "abstain")


def _scores(tp: int, predicted: int, gold: int) -> dict[str, float]:
    precision = tp / predicted if predicted else 0.0
    recall = tp / gold if gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "support": gold,
        "predicted": predicted,
    }


def summarize_predictions(
    rows: list[dict[str, Any]],
    predictions: dict[str, str],
    classifier_errors: list[str] | None = None,
) -> dict[str, Any]:
    """Build a fixed-label confusion matrix and explicit abstention/error lists."""
    matrix = {
        gold: {prediction: 0 for prediction in PREDICTION_LABELS}
        for gold in LABELS
    }
    per_class: dict[str, dict[str, float | int]] = {}
    correct = 0
    predicted_count = 0
    errors = []

    for row in rows:
        gold = row["gold_relation"]
        prediction = predictions.get(row["id"], "abstain")
        if gold not in LABELS:
            raise ValueError(f"Unknown gold relation: {gold}")
        if prediction not in LABELS and prediction not in ("not_retrieved", "abstain"):
            prediction = "abstain"
        matrix[gold][prediction] += 1
        predicted_count += prediction in LABELS
        is_correct = prediction == gold
        correct += is_correct
        if not is_correct:
            errors.append({
                "id": row["id"],
                "gold": gold,
                "predicted": prediction,
                "rationale": row.get("rationale", ""),
            })

    for label in LABELS:
        tp = matrix[label][label]
        predicted = sum(matrix[gold][label] for gold in LABELS)
        gold = sum(matrix[label].values())
        per_class[label] = _scores(tp, predicted, gold)

    macro = {
        metric: round(
            sum(float(per_class[label][metric]) for label in LABELS) / len(LABELS),
            4,
        )
        for metric in ("precision", "recall", "f1")
    }
    overall = _scores(correct, predicted_count, len(rows))
    return {
        "sample_count": len(rows),
        "scored_count": predicted_count,
        "abstain_count": sum(
            1 for row in rows
            if predictions.get(row["id"], "abstain") == "abstain"
        ),
        "not_retrieved_count": sum(
            1 for row in rows
            if predictions.get(row["id"], "abstain") == "not_retrieved"
        ),
        "accuracy": round(correct / len(rows), 4) if rows else 0.0,
        "micro": {
            "precision": overall["precision"],
            "recall": overall["recall"],
            "f1": overall["f1"],
        },
        "macro": macro,
        "per_class": per_class,
        "confusion_matrix": matrix,
        "errors": errors,
        "classifier_errors": classifier_errors or [],
    }


def evaluate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Run candidate retrieval, then classify only annotated pairs it retrieves."""
    claims = []
    evidences_by_id: dict[str, Evidence] = {}
    annotated_pairs = {}
    for row in rows:
        claim = Claim(
            claim_id=row["id"],
            claim_text=row["claim"],
            origin_evidence_ids=[row["evidence_id"]],
        )
        evidence = Evidence(
            evidence_id=row["evidence_id"],
            source_type="web",
            content=row.get("evidence_quote", ""),
            content_type="answer_excerpt",
            independence_key=row.get("independence_key", row["id"]),
        )
        claims.append(claim)
        evidences_by_id[evidence.evidence_id] = evidence
        annotated_pairs[(claim.claim_id, evidence.evidence_id)] = (claim, evidence)

    candidates = retrieve_candidates(claims, list(evidences_by_id.values()))
    retrieved_pairs = {(candidate.claim_id, candidate.evidence_id) for candidate in candidates}
    selected_pairs = [
        pair
        for key, pair in annotated_pairs.items()
        if key in retrieved_pairs
    ]
    raw_predictions, classifier_errors = classify_relations(selected_pairs)
    predictions = {row["id"]: "not_retrieved" for row in rows}
    predictions.update(
        {claim.claim_id: "abstain" for claim, _ in selected_pairs}
    )
    for item in raw_predictions:
        relation = item.get("relation")
        confidence = item.get("confidence")
        claim_id = item.get("claim_id")
        if (
            claim_id
            and relation in VALID_RELATIONS
            and isinstance(confidence, (int, float))
            and 0.0 <= confidence <= 1.0
        ):
            _, downgraded = _decide_status(relation, confidence)
            predictions[claim_id] = downgraded or relation
    report = summarize_predictions(rows, predictions, classifier_errors)
    positive_rows = [row for row in rows if row["gold_relation"] != "no_relation"]
    retrieved_positive = sum(
        (row["id"], row["evidence_id"]) in retrieved_pairs
        for row in positive_rows
    )
    retrieved_annotated = sum(
        (row["id"], row["evidence_id"]) in retrieved_pairs
        for row in rows
    )
    report["candidate_retrieval"] = {
        "annotated_pair_count": len(rows),
        "retrieved_annotated_pair_count": retrieved_annotated,
        "positive_pair_count": len(positive_rows),
        "retrieved_positive_pair_count": retrieved_positive,
        "precision": round(retrieved_positive / retrieved_annotated, 4)
        if retrieved_annotated else 0.0,
        "recall": round(retrieved_positive / len(positive_rows), 4)
        if positive_rows else 0.0,
        "not_retrieved_count": len(rows) - retrieved_annotated,
    }
    report["category_coverage"] = dict(Counter(row["category"] for row in rows))
    report["relation_distribution"] = dict(Counter(row["gold_relation"] for row in rows))
    report["traceable_count"] = sum(
        1 for row in rows
        if (row.get("rationale") or "").strip()
        and (row.get("evidence_quote") or "").strip()
    )
    report["limitations"] = [
        "标注文件只提供 evidence_quote，不含完整 Evidence 正文；候选召回只在这组人工标注的材料池内衡量，不能代表真实检索全集召回率。",
        "no_relation 不属于当前分类器的四个输出标签；其预测会保留为错误，不映射成 mentions。",
        "36 项人工样本不足以证明生产召回率充分，结果不可外推为统计充分证明。",
    ]
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).parent.parent / "data" / "m1_relation_annotations.json"),
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    rows = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    report = evaluate(rows)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("A2-1 Matcher 关系分类器评估")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
