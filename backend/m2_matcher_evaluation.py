#!/usr/bin/env python3
"""M2 Matcher 两层评估（A-M2-4 口径）。

M1 的 evaluate_matcher.py 把检索层漏召回与分类层错判混在一个 accuracy 里报。
本脚本按任务书 A-M2-4 把评估拆成两层，两层的数字分开报、不混算：

一、检索层（CandidateRetriever）
   逐行按「标注结局」计账，no_relation 的三种结局各自计数：
   - 应排除（no_relation）且未召回      → 正确排除（检索层做对了）
   - 应排除但被召回                      → 误召回
   - 应建立关系且召回                    → 正确召回
   - 应建立关系但未召回                  → 漏召回
   另报 召回率 = 正确召回/应建立关系，精确率 = 正确召回/实际召回。

二、分类层（RelationClassifier）
   只看「已召回 且 标注不是 no_relation」的行：
   四类（supports/refutes/supplements/mentions）各自 P/R/F1 + 4×4 混淆矩阵。
   no_relation 不是分类器的输出标签，不计入分类层。

运行：
    python -X utf8 m2_matcher_evaluation.py --dataset ../data/annotations/m2_relation_annotations.json
    # 可选 --retrieval-only：跳过分类（无模型凭据时先固化检索层结果）
    # 可选 --load-classifier <json>：注入先前跑出的分类结果（离线复核用）
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from evidence.candidate_retriever import retrieve_candidates
from evidence.evidence_matcher import _decide_status
from evidence.relation_classifier import classify_relations
from models import Claim, Evidence

CLASSIFIER_LABELS = ("supports", "refutes", "supplements", "mentions")
ALL_LABELS = (*CLASSIFIER_LABELS, "no_relation", "not_retrieved", "abstain")


def _build_pairs(rows: list[dict[str, Any]]) -> tuple[
    list[Claim], list[Evidence], dict[tuple[str, str], tuple[Claim, Evidence]]
]:
    """Build gold pairs and one shared candidate pool from the annotated rows."""
    claims: list[Claim] = []
    evidences_by_id: dict[str, Evidence] = {}
    annotated_pairs: dict[tuple[str, str], tuple[Claim, Evidence]] = {}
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
    return claims, list(evidences_by_id.values()), annotated_pairs


def retrieve_layer(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """检索层：逐行按标注结局计账，no_relation 未召回记为正确排除。"""
    claims, evidences, annotated_pairs = _build_pairs(rows)
    candidates = retrieve_candidates(claims, evidences)
    retrieved = {(c.claim_id, c.evidence_id) for c in candidates}
    score_of = {(c.claim_id, c.evidence_id): c.score for c in candidates}

    outcomes: list[dict[str, Any]] = []
    for row in rows:
        key = (row["id"], row["evidence_id"])
        is_pos = row["gold_relation"] != "no_relation"
        was = key in retrieved
        if not is_pos and not was:
            status = "correct_exclusion"      # 应排除且未召回 → 检索层做对了
        elif not is_pos and was:
            status = "false_recall"            # 应排除但被召回
        elif is_pos and was:
            status = "retrieved_positive"      # 正确召回
        else:
            status = "missed_positive"         # 漏召回
        outcomes.append({
            "id": row["id"],
            "gold_relation": row["gold_relation"],
            "positive": is_pos,
            "retrieved": was,
            "score": score_of.get(key),
            "status": status,
        })

    counts = Counter(o["status"] for o in outcomes)
    positives = sum(1 for o in outcomes if o["positive"])
    retrieved_any = sum(1 for o in outcomes if o["retrieved"])
    recalled = counts["retrieved_positive"]
    return {
        "row_count": len(rows),
        "outcomes": outcomes,
        "correct_exclusion": counts["correct_exclusion"],
        "false_recall": counts["false_recall"],
        "retrieved_positive": recalled,
        "missed_positive": counts["missed_positive"],
        "positive_count": positives,
        "no_relation_count": len(rows) - positives,
        "retrieved_any_count": retrieved_any,
        # 召回率/精确率只统计标注为「应建立关系」的行（A-M2-4 输出要求）
        "recall": round(recalled / positives, 4) if positives else 0.0,
        "precision": round(recalled / retrieved_any, 4) if retrieved_any else 0.0,
    }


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


def _raw_to_preds(raw: list[dict[str, Any]]) -> dict[str, tuple[str, float]]:
    """把 LLM 原始判定转成 每行 id → (最终标签, confidence)，沿用 M1 的阈值降级语义。"""
    preds: dict[str, tuple[str, float]] = {}
    for item in raw:
        rel = item.get("relation")
        conf = item.get("confidence")
        cid = item.get("claim_id")
        if cid and rel in CLASSIFIER_LABELS and isinstance(conf, (int, float)):
            _, downgraded = _decide_status(rel, conf)
            preds[cid] = (downgraded or rel, float(conf))
    return preds


def classify_layer(
    rows: list[dict[str, Any]],
    retrieved_keys: set[tuple[str, str]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """分类层：只看已召回且非 no_relation 的行，输出四类指标 + 4×4 混淆矩阵。

    Returns: (layer_report, pair_details)
    """
    claims, evidences, annotated_pairs = _build_pairs(rows)
    no_rel_ids = {r["id"] for r in rows if r["gold_relation"] == "no_relation"}
    selected = [
        pair for key, pair in annotated_pairs.items()
        if key in retrieved_keys and key[0] not in no_rel_ids
    ]

    raw: list[dict[str, Any]] = []
    classifier_errors: list[str] = []
    if selected:
        raw, classifier_errors = classify_relations(selected)
    preds = _raw_to_preds(raw)
    layer, detail = _compute_layer(rows, retrieved_keys, preds, raw)
    layer["classifier_errors"] = classifier_errors
    return layer, detail


def evaluate(rows: list[dict[str, Any]], retrieval_only: bool = False) -> dict[str, Any]:
    rl = retrieve_layer(rows)
    retrieved_keys = {(o["id"], next(r["evidence_id"] for r in rows if r["id"] == o["id"]))
                      for o in rl["outcomes"] if o["retrieved"]}
    report: dict[str, Any] = {
        "retrieval_layer": rl,
        "category_coverage": dict(Counter(r.get("category", "?") for r in rows)),
        "relation_distribution": dict(Counter(r["gold_relation"] for r in rows)),
        "limitations": [
            "检索层在标注材料池内计账；标注集材料池不等于生产检索全集，数字不可外推为生产召回率。",
            "分类层只覆盖已召回且非 no_relation 的行；no_relation 是标注的第五种情况，不是分类器输出标签。",
            "supplements 样本仍不足 15 条且来源集中，不能据此说明分类质量已充分验证。",
        ],
    }
    if retrieval_only:
        report["classification_layer"] = {"status": "pending",
                                           "reason": "retrieval_only：分类层未运行"}
        return report
    cl, detail = classify_layer(rows, retrieved_keys)
    report["classification_layer"] = cl
    report["pair_details"] = detail
    return report


def save_report(report: dict[str, Any], path: str | Path) -> None:
    """A-M2-5 可复现要求：完整报告落盘，含逐条 confidence 与模型理由（A-M2-3 用）。"""
    Path(path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset",
                        default=str(
                            Path(__file__).parent.parent
                            / "data" / "annotations"
                            / "m2_relation_annotations.json"
                        ))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--retrieval-only", action="store_true",
                        help="只跑检索层（无模型凭据时使用），分类层标记为 pending")
    parser.add_argument("--load-classifier", metavar="JSON",
                        help="离线复核：注入 {id: {relation, confidence}} 重算分类层")
    parser.add_argument("--save", metavar="JSON",
                        help="把完整报告（含逐条明细）写到该文件")
    args = parser.parse_args()

    rows = json.loads(Path(args.dataset).read_text(encoding="utf-8"))

    if args.load_classifier:
        # 离线注入：检索层照跑，分类层用注入值
        rl = retrieve_layer(rows)
        retrieved_keys = {(o["id"], next(r["evidence_id"] for r in rows if r["id"] == o["id"]))
                          for o in rl["outcomes"] if o["retrieved"]}
        injected = json.loads(Path(args.load_classifier).read_text(encoding="utf-8"))
        cl, detail = _rebuild_with_injected(rows, retrieved_keys, injected)
        report: dict[str, Any] = {
            "retrieval_layer": rl,
            "classification_layer": cl,
            "pair_details": detail,
            "category_coverage": dict(Counter(r.get("category", "?") for r in rows)),
            "relation_distribution": dict(Counter(r["gold_relation"] for r in rows)),
        }
    else:
        report = evaluate(rows, retrieval_only=args.retrieval_only)

    if args.save:
        save_report(report, args.save)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    brief = {
        "retrieval_layer": {k: v for k, v in report["retrieval_layer"].items() if k != "outcomes"},
        "classification_layer": (
            "pending" if isinstance(report["classification_layer"], dict)
            and report["classification_layer"].get("status") == "pending"
            else {
                "scored": report["classification_layer"]["scored_pair_count"],
                "per_class": report["classification_layer"]["per_class"],
                "errors": len(report["classification_layer"]["errors"]),
            }
        ),
    }
    print("A-M2 Matcher 两层评估")
    print(json.dumps(brief, ensure_ascii=False, indent=2))


def _rebuild_with_injected(rows, retrieved_keys, injected: dict[str, dict]):
    """离线复核：用注入的 (relation, confidence) 重算分类层，不调用模型。"""
    preds: dict[str, tuple[str, float]] = {}
    for cid, rec in injected.items():
        rel = rec.get("relation")
        conf = rec.get("confidence", 0.0)
        if rel in CLASSIFIER_LABELS:
            _, downgraded = _decide_status(rel, conf)
            preds[cid] = (downgraded or rel, float(conf))
    layer, detail = _compute_layer(rows, retrieved_keys, preds, [])
    layer["classifier_errors"] = ["离线注入模式：未调用模型"]
    return layer, detail


def _compute_layer(rows, retrieved_keys, preds, raw: list[dict[str, Any]]):
    """分类层纯计算（不含 LLM 调用），供注入模式复用。"""
    matrix = {g: {p: 0 for p in CLASSIFIER_LABELS + ("abstain",)} for g in CLASSIFIER_LABELS}
    per_class: dict[str, dict[str, float | int]] = {}
    errors: list[dict[str, Any]] = []
    detail: list[dict[str, Any]] = []
    scored = 0
    correct = 0
    raw_by_id = {it.get("claim_id"): it for it in raw if isinstance(it, dict)}
    for row in rows:
        key = (row["id"], row["evidence_id"])
        gold = row["gold_relation"]
        if key not in retrieved_keys or gold == "no_relation":
            continue
        pred, conf = preds.get(row["id"], ("abstain", 0.0))
        row_pred = pred if pred in CLASSIFIER_LABELS else "abstain"
        matrix[gold][row_pred] += 1
        scored += 1
        ok = row_pred == gold
        correct += ok
        hit = raw_by_id.get(row["id"]) or {}
        d = {
            "id": row["id"], "gold": gold, "predicted": row_pred,
            "confidence": conf, "correct": ok,
            "claim": row["claim"], "evidence_quote": row.get("evidence_quote", ""),
            "rationale": row.get("rationale", ""),
            "model_rationale": hit.get("rationale"),
            "model_evidence_quote": hit.get("evidence_quote"),
        }
        detail.append(d)
        if not ok:
            errors.append(d)
    for label in CLASSIFIER_LABELS:
        tp = matrix[label][label]
        predicted = sum(matrix[g][label] for g in matrix if g in CLASSIFIER_LABELS)
        gold_n = sum(matrix[label].values())
        per_class[label] = _scores(tp, predicted, gold_n)
    layer = {
        "scored_pair_count": scored,
        "abstain_count": sum(1 for d in detail if d["predicted"] == "abstain"),
        "accuracy_on_scored": round(correct / scored, 4) if scored else 0.0,
        "per_class": per_class,
        "confusion_matrix": {g: {p: n for p, n in r.items() if n} for g, r in matrix.items() if any(r.values())},
        "errors": errors,
    }
    return layer, detail


if __name__ == "__main__":
    main()
