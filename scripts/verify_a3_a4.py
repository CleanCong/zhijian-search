#!/usr/bin/env python3
"""A-3 / A-4 的离线复验工具。

## 为什么离线跑，不直接跑真实任务

A-3 是**排序**问题，`retrieve_for_question` 是纯函数：不查库、不调模型、
不做外部检索。离线跑出来的结果与线上完全一致，但不需要额度、不需要服务器，
秒级可复现。

真实任务每次重新检索，Evidence 集合本身会变，前后对比会混进数据噪声，
修好也可能看起来变差。**固定包 + 固定问题**，差异才只可能来自代码。

## 分工

本脚本只产出证据：命中多少、谁被截断、关键 Claim 在不在。
「这个结果算不算修好了」由 A 判断，不由脚本下结论。

## 用法

    # 第一次：存修复前基线
    python scripts/verify_a3_a4.py --save /tmp/a3_before.json

    # A 修复后：与基线对照
    python scripts/verify_a3_a4.py --baseline /tmp/a3_before.json

    # 真实任务重跑出新包后，对比关系分布
    python scripts/verify_a3_a4.py --package data/kp_xxx.json --baseline /tmp/a4_before.json --no-retrieval
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from knowledge.question_retriever import _MAX_CLAIMS, _score, _tokens  # noqa: E402
from knowledge.question_retriever import retrieve_for_question  # noqa: E402
from models import KnowledgePackage  # noqa: E402

DEFAULT_PACKAGE = ROOT / "data" / "kp_6472052179.json"

# 固定问题集：第一条是 P0 的复现用例，后两条是对照组
QUESTIONS = [
    "为什么天空是蓝色",
    "瑞利散射强度和波长是什么关系",
    "为什么海水是咸的",
]
CRITICAL_CLAIM = "cl_b1_001"


def _score_table(package: KnowledgePackage, question: str) -> list[tuple[str, float]]:
    """只算相关度，不猜排序。

    上一版按当前代码复刻了一遍排序，A 一改实现就对不上，会打出假的 WARN。
    这里退到「谁过了阈值、分多少」——这是 A-1 的打分结果，排序怎么变都不影响它，
    而「谁最终入选」一律以 retrieve_for_question 的真实返回为准。
    """
    query_tokens = _tokens(question)
    scored = {
        claim.claim_id: _score(question, claim.claim_text, query_tokens)
        for claim in package.claims
    }
    return sorted(
        ((cid, s) for cid, s in scored.items() if s > 0),
        key=lambda pair: (-pair[1], pair[0]),
    )


def _support_relations(package: KnowledgePackage, claim_id: str) -> dict:
    accepted = [
        r for r in package.claim_evidences
        if r.claim_id == claim_id
        and r.relation in ("supports", "supplements")
        and r.review_status == "accepted"
    ]
    return {
        "accepted_support_count": len(accepted),
        "evidence_ids": sorted({r.evidence_id for r in accepted}),
    }


def run_retrieval(package: KnowledgePackage) -> list[dict]:
    rows: list[dict] = []
    for question in QUESTIONS:
        ctx = retrieve_for_question(package, question)
        picked = [claim.claim_id for claim in ctx.claims]
        scored = _score_table(package, question)
        top_score = scored[0][1] if scored else 0.0
        ties = [cid for cid, score in scored if score == top_score]

        critical_score = next((s for cid, s in scored if cid == CRITICAL_CLAIM), 0.0)
        critical_tied = sum(1 for _, s in scored if s == critical_score) \
            if critical_score > 0 else 0
        rows.append({
            "question": question,
            "query_tokens": sorted(_tokens(question)),
            "above_threshold": len(scored),
            "max_claims": _MAX_CLAIMS,
            "top_score": top_score,
            "tied_at_top": len(ties),
            "returned": picked,
            "critical_claim": CRITICAL_CLAIM,
            "critical_score": round(critical_score, 3),
            "critical_returned": CRITICAL_CLAIM in picked,
            "critical_tied": critical_tied,
            # 过了阈值却没入选 = 被名额挤掉，这才是 A-3 的病灶特征
            "critical_truncated": critical_score > 0 and CRITICAL_CLAIM not in picked,
            "critical_support": _support_relations(package, CRITICAL_CLAIM),
            "evidence_in_context": len(ctx.evidence),
            "not_returned_though_scored": [
                cid for cid, _ in scored if cid not in picked
            ][:8],
            "ranked_preview": [
                {"claim_id": cid, "score": round(score, 3)} for cid, score in scored[:10]
            ],
        })
    return rows


def run_relations(package: KnowledgePackage) -> dict:
    """A-4 用的关系快照。修复后重跑真实任务，再用同一脚本比对新包。"""
    by_claim: dict[str, list[dict]] = {}
    for r in package.claim_evidences:
        by_claim.setdefault(r.claim_id, []).append({
            "evidence_id": r.evidence_id,
            "relation": r.relation,
            "review_status": r.review_status,
            "confidence": r.confidence,
        })
    return {
        "package_id": package.package_id,
        "relation_totals": _totals(package.claim_evidences),
        "refutes": [
            {
                "claim_id": r.claim_id,
                "evidence_id": r.evidence_id,
                "review_status": r.review_status,
                "confidence": r.confidence,
                "rationale": (r.rationale or "")[:200],
                "all_relations_of_claim": by_claim.get(r.claim_id, []),
            }
            for r in package.claim_evidences if r.relation == "refutes"
        ],
        "credibility_missing": sum(
            1 for e in package.evidence if e.credibility is None
        ),
        "evidence_total": len(package.evidence),
    }


def _totals(relations) -> dict:
    out: dict[str, int] = {}
    for r in relations:
        out[r.relation] = out.get(r.relation, 0) + 1
    return out


def render(rows: list[dict], relations: dict, baseline: dict | None) -> str:
    lines: list[str] = []
    base_rows = {}
    if baseline:
        base_rows = {row["question"]: row for row in baseline.get("retrieval", [])}

    lines.append(f"包 {relations['package_id']} · {relations['relation_totals']}")
    lines.append(
        f"证据 {relations['evidence_total']} 条，其中 credibility 缺失 "
        f"{relations['credibility_missing']} 条"
    )
    lines.append("")

    for row in rows:
        mark = "OK  " if row["critical_returned"] else (
            "TRUNC" if row["critical_truncated"] else "MISS"
        )
        lines.append(f"[{mark}] {row['question']}")
        lines.append(
            f"       过阈值 {row['above_threshold']} 条，上限 {row['max_claims']}，"
            f"最高分 {row['top_score']:.2f}，同分 {row['tied_at_top']} 条，"
            f"实际返回 {len(row['returned'])} 条"
        )
        lines.append(
            f"       {CRITICAL_CLAIM} 得分 {row['critical_score']:.2f}"
            + (f"（同分 {row['critical_tied']} 条）" if row["critical_tied"] else "")
            + f"、入选={row['critical_returned']}、"
            f"accepted 支持关系 {row['critical_support']['accepted_support_count']} 条"
        )
        lines.append(f"       上下文证据 {row['evidence_in_context']} 条")
        if row["not_returned_though_scored"]:
            lines.append(
                f"       过阈值未入选：{', '.join(row['not_returned_though_scored'])}"
            )

        old = base_rows.get(row["question"])
        if old:
            delta = [
                f"{k}: {old.get(k)} → {row.get(k)}"
                for k in ("critical_returned", "critical_truncated",
                          "above_threshold", "evidence_in_context")
                if old.get(k) != row.get(k)
            ]
            lines.append("       对照基线：" + ("；".join(delta) if delta else "无变化"))
        lines.append("")

    lines.append(f"refutes 共 {len(relations['refutes'])} 条")
    for item in relations["refutes"]:
        lines.append(
            f"  {item['claim_id']} ← {item['evidence_id']} "
            f"[{item['review_status']} {item['confidence']}]"
        )
        lines.append(f"    {item['rationale']}")
    if baseline:
        old = baseline.get("relations", {})
        if old.get("relation_totals") != relations["relation_totals"]:
            lines.append(
                f"\n关系分布变化：{old.get('relation_totals')} → {relations['relation_totals']}"
            )
        if len(old.get("refutes", [])) != len(relations["refutes"]):
            lines.append(
                f"refutes 数量变化：{len(old.get('refutes', []))} → {len(relations['refutes'])}"
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="A-3 排序 / A-4 关系的离线复验")
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--baseline", type=Path, help="修复前保存的快照")
    parser.add_argument("--save", type=Path, help="保存本次快照")
    parser.add_argument("--no-retrieval", action="store_true",
                        help="只输出关系快照（真实重跑出的包不需要再跑离线检索）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而非表格")
    args = parser.parse_args()

    if not args.package.exists():
        print(f"找不到包文件：{args.package}", file=sys.stderr)
        return 2

    raw = json.loads(args.package.read_text(encoding="utf-8"))
    package = KnowledgePackage.model_validate(raw.get("data") or raw)

    rows = [] if args.no_retrieval else run_retrieval(package)
    relations = run_relations(package)
    snapshot = {"package": str(args.package), "retrieval": rows, "relations": relations}

    baseline = None
    if args.baseline:
        if not args.baseline.exists():
            print(f"找不到基线：{args.baseline}", file=sys.stderr)
            return 2
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))

    if args.json:
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    else:
        print(render(rows, relations, baseline))

    if args.save:
        args.save.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n快照已保存：{args.save}")

    # 只在「关键 Claim 没进上下文」这一项上给退出码，其它一律人工判断
    if rows and any(not row["critical_returned"] for row in rows[:1]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
