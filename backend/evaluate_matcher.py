#!/usr/bin/env python3
"""M1 Matcher 人工标注集评估入口。"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).parent.parent / "data" / "m1_relation_annotations.json"),
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    rows = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    category_counts = Counter(row["category"] for row in rows)
    relation_counts = Counter(row["gold_relation"] for row in rows)
    traceable = sum(
        1
        for row in rows
        if (row.get("rationale") or "").strip()
        and (row.get("evidence_quote") or "").strip()
    )

    metrics = {
        "sample_count": len(rows),
        "category_coverage": dict(category_counts),
        "relation_distribution": dict(relation_counts),
        "traceable_count": traceable,
        "traceable_ratio": traceable / len(rows) if rows else 0.0,
        "limitation": "样本规模为人工评估集，不足以证明生产召回率充分；不得外推为统计充分证明。",
    }

    if args.json:
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        return

    print("A2-1 Matcher 标注集评估")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
