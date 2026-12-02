"""生成一份包含 supported / partially_supported / disputed / insufficient 的 M1 包样例。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, ClaimEvidence, Controversy, Evidence, KnowledgePackage, Viewpoint


def evidence(eid: str, key: str, text: str) -> Evidence:
    return Evidence(
        evidence_id=eid,
        source_type="zhihu",
        content=text,
        content_type="answer_excerpt",
        independence_key=key,
    )


def main() -> None:
    evidences = [
        evidence("ev_supported_1", "source_supported_1", "压力差形成向上的压力合力，是升力的重要机制。"),
        evidence("ev_supported_2", "source_supported_2", "机翼上下表面压力差确实会产生净向上力。"),
        evidence("ev_partial", "source_partial", "基站可以自动集尘，减少人工倒灰。"),
        evidence("ev_support_dispute", "source_dispute_support", "伯努利效应有助于解释部分压力差。"),
        evidence("ev_refute_dispute", "source_dispute_refute", "伯努利效应不能完整解释机翼升力。"),
        evidence("ev_insufficient", "source_insufficient", "定制柜可能有不同颜色款式。"),
    ]
    claims = [
        Claim(claim_id="c_supported", claim_text="压力差是升力的重要机制", claim_type="mechanism"),
        Claim(claim_id="c_partial", claim_text="扫地机器人基站可减少倒灰工作", claim_type="experience"),
        Claim(claim_id="c_disputed", claim_text="伯努利效应可以完整解释升力", claim_type="mechanism"),
        Claim(claim_id="c_insufficient", claim_text="定制柜甲醛一定超标", claim_type="fact"),
    ]
    relations = [
        ClaimEvidence(claim_id="c_supported", evidence_id="ev_supported_1", relation="supports", confidence=0.95, review_status="accepted"),
        ClaimEvidence(claim_id="c_supported", evidence_id="ev_supported_2", relation="supports", confidence=0.93, review_status="accepted"),
        ClaimEvidence(claim_id="c_partial", evidence_id="ev_partial", relation="supports", confidence=0.91, review_status="accepted"),
        ClaimEvidence(claim_id="c_disputed", evidence_id="ev_support_dispute", relation="supplements", confidence=0.88, review_status="accepted"),
        ClaimEvidence(claim_id="c_disputed", evidence_id="ev_refute_dispute", relation="refutes", confidence=0.90, review_status="accepted"),
        ClaimEvidence(claim_id="c_insufficient", evidence_id="ev_insufficient", relation="mentions", confidence=0.72, review_status="accepted"),
    ]
    package = KnowledgePackage(
        package_id="kp_m1_four_states",
        query="飞机为什么能飞起来？",
        depth="beginner",
        claims=claims,
        evidence=evidences,
        claim_evidences=relations,
        consensus=["c_supported"],
        controversies=[
            Controversy(
                controversy_id="ct_c_disputed",
                title="关于伯努利效应是否能完整解释升力存在分歧",
                claim_ids=["c_disputed"],
                evidence_ids=["ev_support_dispute", "ev_refute_dispute"],
                viewpoints=[
                    Viewpoint(
                        position="伯努利效应可以解释部分压力差",
                        claim_ids=["c_disputed"],
                        evidence_ids=["ev_support_dispute"],
                    ),
                    Viewpoint(
                        position="伯努利效应不能完整解释升力",
                        claim_ids=["c_disputed"],
                        evidence_ids=["ev_refute_dispute"],
                    ),
                ],
            )
        ],
        unresolved_questions=[
            "定制柜甲醛是否超标尚缺少板材检测和胶水检测证据",
        ],
    ).finalize()

    package.assert_ready()
    output = Path(__file__).parent.parent.parent / "data" / "m1_knowledge_package_four_states.json"
    output.write_text(json.dumps(package.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
