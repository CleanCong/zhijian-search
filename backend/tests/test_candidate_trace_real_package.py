"""用真实知识包验证候选轨迹的完整性与量级。

单测里手写的 6 对候选证明不了真实规模下不出错：
真实包是 10 Claim × 24 Evidence = 240 对，全量记录约 50KB。
这个用例专门盯两件事——
  1. 四类之和 == claims × evidences（不能漏记）
  2. 过滤原因与未分析原因不混写（A 要按原因归因）

不调模型：allow_llm=False，只走候选召回与记账。
"""

import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND))

from evidence.evidence_matcher import match_evidence  # noqa: E402
from knowledge.candidate_trace import (  # noqa: E402
    STATE_FILTERED,
    STATE_NOT_ANALYZED,
    CandidateLedger,
)
from models import Claim, Evidence  # noqa: E402

PKG_FILE = BACKEND.parent / "data" / "kp_6449947864.json"


@pytest.mark.skipif(not PKG_FILE.exists(), reason="缺少真实包导出文件")
def test_real_package_reconciles_and_separates_reasons():
    payload = json.loads(PKG_FILE.read_text(encoding="utf-8"))["data"]
    claims = [Claim.model_validate(c) for c in payload["claims"]]
    evidences = [Evidence.model_validate(e) for e in payload["evidence"]]

    ledger = CandidateLedger(task_id="task_real")
    match_evidence(claims, evidences, allow_llm=False, ledger=ledger)
    trace = ledger.to_payload(len(claims), len(evidences))

    expected = len(claims) * len(evidences)
    assert trace["pairs_expected"] == expected
    assert trace["pairs_recorded"] == expected
    assert trace["counts"]["reconciled"] is True

    # 未启用模型时：入池的都记「未分析」，被 Top-N 截掉的记「过滤」
    assert trace["counts"][STATE_FILTERED] > 0
    assert trace["counts"][STATE_NOT_ANALYZED] > 0
    assert trace["defer_reasons"] == {"budget": trace["counts"][STATE_NOT_ANALYZED]}
    assert "budget" not in trace["filter_reasons"]

    # 每条明细都要能指到具体 Claim + Evidence，否则无法归因
    sample = trace["candidates"][0]
    assert sample["claim_id"].startswith("cl_")
    assert sample["evidence_id"].startswith("ev_")
    assert sample["state"] in {
        "filtered", "not_analyzed", "analyzed_not_supporting", "analyzed_supporting",
    }
    # 「没找到」不进候选明细，只以槽位/无候选 Claim 的形式出现
    assert "not_found" in trace
    assert trace["not_found"]["retrieval_empty_slots"] == 0
