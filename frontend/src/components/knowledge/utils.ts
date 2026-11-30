import type {
  Claim,
  ClaimEvidence,
  Confidence,
  Evidence,
  Relation,
} from '../../types/package'

export const CONFIDENCE_LABEL: Record<Confidence, string> = {
  high: '有支撑',
  medium: '部分支持',
  low: '有分歧',
}

export const RELATION_LABEL: Record<Relation, string> = {
  supports: '支持',
  supplements: '补充',
  refutes: '反驳',
}

/**
 * 取一条主张对应的来源。
 * 注意：Mock 里 claim.evidence_ids 是空的，真实来源在 origin_evidence_ids
 * 与 claim_evidences 的映射里 —— 两处都要收，不能让来源面板是空的。
 */
export function getClaimEvidence(
  claim: Claim,
  evidence: Evidence[],
  links: ClaimEvidence[],
): { item: Evidence; relation: Relation; quote: string }[] {
  const byId = new Map(evidence.map((item) => [item.evidence_id, item]))

  const ids = new Set<string>([
    ...claim.origin_evidence_ids,
    ...claim.evidence_ids,
    ...links
      .filter((link) => link.claim_id === claim.claim_id)
      .map((link) => link.evidence_id),
  ])

  const result: { item: Evidence; relation: Relation; quote: string }[] = []
  for (const id of ids) {
    const item = byId.get(id)
    if (!item) continue
    const link = links.find(
      (entry) => entry.claim_id === claim.claim_id && entry.evidence_id === id,
    )
    result.push({
      item,
      relation: link?.relation ?? 'supplements',
      quote: link?.evidence_quote ?? '',
    })
  }
  return result
}

/** 来源小字：作者 · 年份 · 平台。数据里没有赞同数字段，不编造。 */
export function sourceLine(item: Evidence): string {
  const year = item.published_at ? item.published_at.slice(0, 4) : ''
  return [item.author, year, item.source_name].filter(Boolean).join(' · ')
}

/** 收起理由：完全来自真实字段，不编造过滤数量。 */
export function collapseReason(claim: Claim): string {
  const reasons: string[] = []
  if (claim.evidence_status === 'disputed') reasons.push('存在相互矛盾的说法')
  if (claim.refuting_source_count > 0) {
    reasons.push(`有 ${claim.refuting_source_count} 条来源提出反驳`)
  }
  if (claim.independent_source_count === 0) reasons.push('缺少独立来源交叉验证')
  if (reasons.length === 0) reasons.push('支撑强度较低，暂不放在主要说法中')
  return reasons.join('；') + '。'
}
