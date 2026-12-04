#!/usr/bin/env python3
"""Build the M2 evaluation set from in-scope M1 rows and sourced additions."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASE_PATH = ROOT / "data" / "m1_relation_annotations.json"
ADDITIONS_PATH = ROOT / "data" / "annotations" / "m2_matcher_additions.json"
OUTPUT_PATH = ROOT / "data" / "annotations" / "m2_relation_annotations.json"

# Exclude out-of-scope topics and the two M1 cases whose labels are under review.
BASE_IDS = {
    "a01", "a02", "a03", "a04",
    "a09", "a10",
    "a13", "a14", "a15", "a16", "a17", "a18", "a19",
    "a25", "a26",
    "a32", "a33", "a34", "a35", "a36",
}
LABEL_OVERRIDES = {
    "a04": (
        "refutes",
        "M2复核：Claim声称伯努利效应是“完整”解释，Evidence明确指出其适用范围有限；"
        "按Claim原句否定完整性。M1旧标签supplements，且该行缺少来源URL和完整材料正文。",
    ),
    "a17": (
        "refutes",
        "M2复核：Claim声称课本解释“完全错误”，Evidence指出解释过于简化但压力差机制仍成立；"
        "材料否定“完全错误”。M1旧标签supplements，且该行缺少来源URL和完整材料正文。",
    ),
}


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"{path} must contain a JSON array of objects")
    return rows


def main() -> None:
    base_by_id = {row["id"]: row for row in load_rows(BASE_PATH)}
    missing = BASE_IDS - base_by_id.keys()
    if missing:
        raise ValueError(f"Missing expected M1 rows: {', '.join(sorted(missing))}")

    base = [dict(base_by_id[row_id]) for row_id in sorted(BASE_IDS)]
    for row in base:
        if row["id"] in LABEL_OVERRIDES:
            row["legacy_gold_relation"] = row["gold_relation"]
            row["gold_relation"], row["rationale"] = LABEL_OVERRIDES[row["id"]]
    additions = load_rows(ADDITIONS_PATH)
    rows = base + additions
    ids = [row.get("id") for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Annotation IDs must be unique")

    labels = Counter(row.get("gold_relation") for row in rows)
    if len(rows) < 45:
        raise ValueError(f"Expected at least 45 rows; got {len(rows)}")
    OUTPUT_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(OUTPUT_PATH.relative_to(ROOT)),
        "rows": len(rows),
        "relations": dict(sorted(labels.items())),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
