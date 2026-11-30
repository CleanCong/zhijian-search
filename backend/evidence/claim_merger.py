"""Claim 合并与去重。

## 为什么这里必须保守

用户的原话是「同义命题可合并；**不同限定或冲突命题不能误合并**」。
两句要求冲突时，优先满足后者。

误合并的代价：
    模型抽出「2000 元档差距不大」和「差距不大」两条
    → 合并成「差距不大」
    → 用户以为所有价位都差不多
    → 实际上 4000 元档差距很明显

漏合并的代价：
    两条几乎一样的说法都留着
    → 界面上重复出现两次
    → 难看，但不会误导

## 所以判定用「强条件」而非相似度

不采用 Jaccard 阈值。原因：中文短句的字符 2-gram 相似度极低。
    机翼产生升力  vs  升力来自机翼
    交集 {机翼, 升力}，并集 8 个 → Jaccard 只有 0.25
同义改写会被判为不同，而 0.25 这个量级又和无关句子区分不开。

改用两个强条件，任一满足才合并：

    条件 A：归一化后完全相同
    条件 B：归一化后一条是另一条的子串，且长度差不超过 30%

## 限定条件参与判断

即使文本相同，**scope 或 qualifiers 不同就不合并**。
「差距不大（2000 元档）」和「差距不大（4000 元档）」是两条。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from models import Claim

# 子串包含时，长度差容忍度（长句比短句多出不超过 30% 才算同一句）
CONTAIN_RATIO = 1.3


@dataclass
class MergeReport:
    input_count: int = 0
    output_count: int = 0
    merged_groups: int = 0
    merges: list[dict] = field(default_factory=list)     # 每一次合并的明细
    skipped: list[dict] = field(default_factory=list)    # 相似但因限定不同而保留的

    def to_dict(self) -> dict:
        return {
            "input_count": self.input_count,
            "output_count": self.output_count,
            "merged_groups": self.merged_groups,
            "removed": self.input_count - self.output_count,
            "merges": self.merges,
            "skipped": self.skipped,
        }

    def summary_line(self) -> str:
        return (f"{self.input_count} 条 → {self.output_count} 条"
                f"（合并 {self.merged_groups} 组，保留 {len(self.skipped)} 组疑似同义）")


def _norm(text: str) -> str:
    """归一化：去空白、去标点、小写。与 Claim.normalized_text 保持一致。"""
    t = re.sub(r"\s+", "", text or "")
    t = re.sub(r"[，。、；：！？,.;:!?\"'“”‘’（）()【】\[\]…—\-·]", "", t)
    return t.lower()


def _same_scope(a: Claim, b: Claim) -> bool:
    if (a.scope or "") != (b.scope or ""):
        return False
    return set(a.qualifiers or []) == set(b.qualifiers or [])


def _is_substring(a: str, b: str) -> bool:
    """短的是否为长的子串，且长度相近。"""
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if not short or not long:
        return False
    if short not in long:
        return False
    return len(long) / len(short) <= CONTAIN_RATIO


def merge_claims(claims: list[Claim]) -> tuple[list[Claim], MergeReport]:
    """合并同义 Claim。

    返回 (去重后的列表, 报告)。不改动入参对象，返回的是新构造的 Claim。
    """
    report = MergeReport(input_count=len(claims))
    if not claims:
        return [], report

    kept: list[Claim] = []

    for claim in claims:
        norm = _norm(claim.claim_text)
        hit: Claim | None = None
        hit_reason = ""

        for existing in kept:
            ex_norm = _norm(existing.claim_text)

            # 文本先判同义
            if norm == ex_norm:
                reason = "完全相同"
            elif _is_substring(norm, ex_norm):
                reason = "子串包含"
            else:
                continue

            # 再看限定：不一致就不合并，但要记下来，等人看
            if not _same_scope(existing, claim):
                report.skipped.append({
                    "a": existing.claim_text,
                    "b": claim.claim_text,
                    "a_scope": existing.scope,
                    "b_scope": claim.scope,
                    "reason": "文本同义但限定不同，保留为两条",
                })
                continue

            hit = existing
            hit_reason = reason
            break

        if hit is None:
            kept.append(claim.model_copy(deep=True))
            continue

        # 合并：保留更完整的表述，来源取并集
        if len(claim.claim_text) > len(hit.claim_text):
            hit.claim_text = claim.claim_text
            hit.normalized_text = claim.normalized_text or norm
        hit.origin_evidence_ids = list(dict.fromkeys([*hit.origin_evidence_ids,
                                                      *claim.origin_evidence_ids]))
        if len(claim.explanation or "") > len(hit.explanation or ""):
            hit.explanation = claim.explanation

        report.merged_groups += 1
        report.merges.append({
            "kept": hit.claim_id,
            "merged": claim.claim_id,
            "text": hit.claim_text,
            "reason": hit_reason,
            "evidence_merged": len(hit.origin_evidence_ids),
        })

    report.output_count = len(kept)
    return kept, report


def dedupe_exact(claims: list[Claim]) -> tuple[list[Claim], int]:
    """只做完全相同去重，不做任何推断。保守场景用这个。"""
    seen: dict[str, Claim] = {}
    removed = 0
    for c in claims:
        key = _norm(c.claim_text)
        if key in seen:
            seen[key].origin_evidence_ids = list(dict.fromkeys(
                [*seen[key].origin_evidence_ids, *c.origin_evidence_ids]))
            removed += 1
            continue
        seen[key] = c.model_copy(deep=True)
    return list(seen.values()), removed
