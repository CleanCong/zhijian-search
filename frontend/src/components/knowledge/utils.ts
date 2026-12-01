import type {
  Claim,
  ClaimEvidence,
  Confidence,
  Controversy,
  Evidence,
  EvidenceStatus,
  KnowledgePackage,
  Relation,
} from '../../types/package'

export const CONFIDENCE_LABEL: Record<Confidence, string> = {
  high: '有支撑',
  medium: '部分支持',
  low: '有分歧',
}

// 证据状态与展示置信度是两个维度，标签不能混用。
// insufficient 只表示「证据不足」，不表示「分析未完成」（后者由 B-Q1 的 trace 字段标注）。
export const STATUS_LABEL: Record<EvidenceStatus, string> = {
  supported: '有支持证据',
  partially_supported: '部分支持',
  disputed: '存在分歧',
  insufficient: '证据不足',
}

// mentions 有两种语义：accepted 时是真实判断「仅提及」；
// pending 时只是占位值，应显示「待判断」（展示层语义修复见 B2-1）。
export const RELATION_LABEL: Record<Relation, string> = {
  supports: '支持',
  supplements: '补充',
  refutes: '反驳',
  mentions: '仅提及',
}

/**
 * 来源的四种语义。只有 relation 是真实的关系判断：
 * origin 是「这条结论从它抽取」，pending 是「还没判」，unjudged 是「没有采信的关系记录」。
 * 三者都不是支持/反驳证据，不能当票数用。
 */
export type SourceKind = 'relation' | 'origin' | 'pending' | 'unjudged'

export interface ClaimSource {
  item: Evidence
  kind: SourceKind
  relation: Relation | null
  label: string
  quote: string
}

export const SOURCE_LABEL: Record<Exclude<SourceKind, 'relation'>, string> = {
  origin: '抽取来源',
  pending: '待判断',
  unjudged: '关系尚未判定',
}

/**
 * 取一条主张对应的来源，并标明每条来源的语义。
 *
 * 关键规则：
 * - 只有 review_status=accepted 的 ClaimEvidence 才展示真实 relation；
 * - pending 的 mentions 是占位值，一律显示「待判断」，不能说成「仅提及」；
 * - origin_evidence_ids 只表示抽取来源，不默认成 supplements；
 * - 同一条 Evidence 只出现一次（来源数量 ≠ 支持证据数量）。
 */
export function getClaimEvidence(
  claim: Claim,
  evidence: Evidence[],
  links: ClaimEvidence[],
): ClaimSource[] {
  const byId = new Map(evidence.map((item) => [item.evidence_id, item]))
  const claimLinks = links.filter((link) => link.claim_id === claim.claim_id)
  const originIds = new Set(claim.origin_evidence_ids)
  const evidenceIds = new Set(claim.evidence_ids)

  // Set 去重：同一条材料即使同时出现在 origin / evidence / claim_evidences 里也只列一次
  const ids = new Set<string>([
    ...claim.origin_evidence_ids,
    ...claim.evidence_ids,
    ...claimLinks.map((link) => link.evidence_id),
  ])

  const result: ClaimSource[] = []
  for (const id of ids) {
    const item = byId.get(id)
    if (!item) continue

    const related = claimLinks.filter((link) => link.evidence_id === id)
    const accepted = related.find((link) => link.review_status === 'accepted')
    const pending = related.find((link) => link.review_status === 'pending')

    if (accepted) {
      result.push({
        item,
        kind: 'relation',
        relation: accepted.relation,
        label: RELATION_LABEL[accepted.relation],
        quote: accepted.evidence_quote,
      })
    } else if (pending) {
      result.push({
        item,
        kind: 'pending',
        relation: null,
        label: SOURCE_LABEL.pending,
        quote: pending.evidence_quote,
      })
    } else if (related.length > 0 || evidenceIds.has(id)) {
      result.push({
        item,
        kind: 'unjudged',
        relation: null,
        label: SOURCE_LABEL.unjudged,
        quote: related[0]?.evidence_quote ?? '',
      })
    } else if (originIds.has(id)) {
      result.push({
        item,
        kind: 'origin',
        relation: null,
        label: SOURCE_LABEL.origin,
        quote: '',
      })
    }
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
  if (reasons.length === 0) reasons.push('支撑强度较低，已折叠')
  return reasons.join('；') + '。'
}

export interface DisplayClaim {
  claim: Claim
  collapsed: boolean
}

/**
 * 全部 Claim 都返回；低可信只标记折叠，不删除、不重排。
 * 孤儿低可信（没被任何争议引用）同样在这里，否则用户永远看不到它。
 * UI 的过滤不能改变知识结论——这里没有 filter。
 */
export function displayClaims(pkg: KnowledgePackage): DisplayClaim[] {
  return pkg.claims.map((claim) => ({
    claim,
    collapsed: claim.display_confidence === 'low',
  }))
}

/** 全部争议都返回，不再只取 controversies[0]。 */
export function allControversies(pkg: KnowledgePackage): Controversy[] {
  return pkg.controversies
}
