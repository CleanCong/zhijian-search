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

`merge_claims` 和 `dedupe_exact` 都必须遵守这条，两个入口不能一个守一个不守。

## 调用顺序约定（重要）

    extract → merge → match

合并会删除重复项、保留其中一个 claim_id。如果先做了 match、
再来 merge，ClaimEvidence 里指向被删 ID 的引用就会悬空。
report.id_map 记录了「被删 ID → 保留 ID」的映射，
万一顺序反了可以据此迁移，但正确做法是按上面的顺序调用。

## 与 A1 的职责边界

    A1 抽取器：允许模型对「明确相同、限定一致」的命题做跨材料归并
              （同一件事在多篇材料里出现，抽成一条，origin 填多篇）
    A2 本模块：只做**保守的字面级重复**合并，不做语义推断

所以 A2 只能宣称"清理了字面重复"，不能宣称"完成了语义去重"。
语义层面的判断在 A1 的 prompt 里做，因为模型能看到全部材料。

## topic 为什么不参与合并判定

topic 更像分类标签而非命题的一部分：同一句话可能被标到
「飞机升力」或「空气动力学」，但这不代表它变成了两个说法。
真正决定适用范围的是 scope 和 qualifiers。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from models import Claim
from models.claim import normalize_claim_text

# 子串包含时，长度差容忍度（长句比短句多出不超过 30% 才算同一句）
CONTAIN_RATIO = 1.3


@dataclass
class MergeReport:
    input_count: int = 0
    output_count: int = 0

    # 两个指标含义不同，不能混用：
    #   merge_events  合并动作发生的次数（A+B+C → A 记为 2 次）
    #   merged_groups 最终被合并过的组数（上面那例记为 1 组）
    merge_events: int = 0
    merged_groups: int = 0

    merges: list[dict] = field(default_factory=list)     # 每一次合并的明细
    skipped: list[dict] = field(default_factory=list)    # 相似但因限定不同而保留的

    # 被合并掉的 claim_id → 保留下来的 claim_id。
    # 合并会删除重复项，如果有任何地方在合并之前引用了这些 ID，
    # 必须用这张表迁移，否则引用悬空。
    # 约定：先 extract → merge，再 match，就能避免这个问题；
    # 这张表是为了万一顺序反了还能救回来。
    id_map: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "input_count": self.input_count,
            "output_count": self.output_count,
            "merge_events": self.merge_events,
            "merged_groups": self.merged_groups,
            "removed": self.input_count - self.output_count,
            "merges": self.merges,
            "skipped": self.skipped,
            "id_map": self.id_map,
        }

    def summary_line(self) -> str:
        return (f"{self.input_count} 条 → {self.output_count} 条"
                f"（{self.merged_groups} 组、{self.merge_events} 次合并，"
                f"保留 {len(self.skipped)} 组疑似同义）")


# 统一复用模型层的标准化，不在 merger 里维护第二套规则。
# 两套规则一旦分叉，测试会通过但线上合并行为与预期不一致。
_norm = normalize_claim_text


def _normalize_qualifiers(values) -> tuple[str, ...]:
    """限定条件的唯一标准化方式。

    两个入口（merge_claims / dedupe_exact）必须用同一个函数，
    否则 ["忽略压缩性", "忽略压缩性"] 在一边算重复、另一边不算。
    按集合语义处理：去空、去重、排序。
    """
    if not values:
        return ()
    cleaned = {str(v).strip() for v in values if str(v).strip()}
    return tuple(sorted(cleaned))


def _same_scope(a: Claim, b: Claim) -> bool:
    """限定条件是否一致。文本相同但限定不同，绝不能合并。"""
    if (a.scope or "") != (b.scope or ""):
        return False
    return _normalize_qualifiers(a.qualifiers) == _normalize_qualifiers(b.qualifiers)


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
    merged_ids: set[str] = set()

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
            # 不用外部传入的 normalized_text（可能和 claim_text 不一致），重算
            hit.normalized_text = _norm(hit.claim_text)
        hit.origin_evidence_ids = list(dict.fromkeys([*hit.origin_evidence_ids,
                                                      *claim.origin_evidence_ids]))
        if len(claim.explanation or "") > len(hit.explanation or ""):
            hit.explanation = claim.explanation

        report.merge_events += 1
        report.id_map[claim.claim_id] = hit.claim_id
        if hit.claim_id not in merged_ids:
            merged_ids.add(hit.claim_id)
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


def _dedupe_key(c: Claim) -> tuple[str, str, tuple[str, ...]]:
    """去重键：文本 + 限定条件。

    只按文本做键是错的 ——
    「差距不大（2000 元档）」和「差距不大（4000 元档）」会被合成一条，
    这正是本项目最不能犯的错。
    """
    return (_norm(c.claim_text), c.scope or "", _normalize_qualifiers(c.qualifiers))


def dedupe_exact(claims: list[Claim]) -> tuple[list[Claim], int]:
    """只做"文本与限定都完全相同"的去重，不做任何推断。

    比 merge_claims 更保守：不处理子串包含，只处理完全重复。
    """
    seen: dict[tuple[str, str, tuple[str, ...]], Claim] = {}
    removed = 0
    for c in claims:
        key = _dedupe_key(c)
        if key in seen:
            merged = list(dict.fromkeys([*seen[key].origin_evidence_ids,
                                         *c.origin_evidence_ids]))
            seen[key].origin_evidence_ids = merged
            removed += 1
            continue
        seen[key] = c.model_copy(deep=True)
    return list(seen.values()), removed
