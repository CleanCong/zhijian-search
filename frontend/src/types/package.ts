// 知识包的 UI 类型：全部从 OpenAPI 生成类型派生（src/types/api.ts 自动生成，勿手改）。
// 这里只做「后端可选字段 → UI 必填字段」的显式收窄；
// 关键可空字段（url / confidence / review_status）保留原始语义，不用 as any 或无条件断言。

import type { components } from './api'

type Schemas = components['schemas']
type ApiClaim = Schemas['Claim']
type ApiEvidence = Schemas['Evidence']
type ApiClaimEvidence = Schemas['ClaimEvidence']
export type ApiKnowledgePackage = Schemas['KnowledgePackage']
type ApiControversy = Schemas['Controversy']
type ApiViewpoint = Schemas['Viewpoint']
type ApiAnalogy = Schemas['Analogy']
type ApiGlossaryItem = Schemas['GlossaryItem']
type ApiRelatedQuestion = Schemas['RelatedQuestion']

// 四个状态以 Schema 为准：insufficient，不是 unsupported。
export type EvidenceStatus = ApiClaim['evidence_status']
export type Confidence = NonNullable<ApiClaim['model_confidence']>
// 四种关系以 Schema 为准：supports / refutes / supplements / mentions。
// 注意 mentions 在 review_status=pending 时只是占位值，不代表已判定。
export type Relation = ApiClaimEvidence['relation']
export type ReviewStatus = ApiClaimEvidence['review_status']
export type Depth = NonNullable<ApiKnowledgePackage['depth']>

// 以下 UI 类型保证组件需要的字段存在；缺失值由数据适配层补默认值。
// 保留可空性：Evidence.url 可能为 null，ClaimEvidence.confidence 可能为 null。

export type Claim = Omit<
  ApiClaim,
  'topic' | 'qualifiers' | 'origin_evidence_ids' | 'evidence_ids'
> & {
  topic: string
  qualifiers: string[]
  origin_evidence_ids: string[]
  evidence_ids: string[]
}

export type Evidence = Omit<
  ApiEvidence,
  | 'source_name'
  | 'title'
  | 'url'
  | 'author'
  | 'content'
  | 'published_at'
  | 'source_question_id'
  | 'credibility'
  | 'retrieval_channels'
  | 'normalized_url'
  | 'raw_metadata'
> & {
  source_name: string
  title: string
  url: string | null
  author: string | null
  content: string
  published_at: string | null
  source_question_id: string | null
  credibility: Confidence | null
  retrieval_channels: string[]
  normalized_url: string | null
  raw_metadata: unknown
}

export type ClaimEvidence = Omit<
  ApiClaimEvidence,
  'confidence' | 'rationale' | 'evidence_quote'
> & {
  confidence: number | null
  rationale: string
  evidence_quote: string
}

export type Viewpoint = Omit<ApiViewpoint, 'claim_ids' | 'evidence_ids'> & {
  claim_ids: string[]
  evidence_ids: string[]
}

export type Controversy = Omit<
  ApiControversy,
  'description' | 'claim_ids' | 'evidence_ids' | 'viewpoints'
> & {
  description: string
  claim_ids: string[]
  evidence_ids: string[]
  viewpoints: Viewpoint[]
}

export type GlossaryItem = Omit<ApiGlossaryItem, 'related_claim_ids'> & {
  related_claim_ids: string[]
}

export type RelatedQuestion = Omit<
  ApiRelatedQuestion,
  'question_id' | 'reason' | 'source' | 'url'
> & {
  question_id: string
  reason: string
  source: NonNullable<ApiRelatedQuestion['source']>
  url: string | null
}

export type Analogy = Omit<
  ApiAnalogy,
  'mappings' | 'limitations' | 'related_claim_ids'
> & {
  mappings: { from: string; to: string }[]
  limitations: string[]
  related_claim_ids: string[]
}

export type KnowledgePackage = Omit<
  ApiKnowledgePackage,
  | 'claims'
  | 'evidence'
  | 'claim_evidences'
  | 'consensus'
  | 'controversies'
  | 'unresolved_questions'
  | 'analogy'
  | 'glossary'
  | 'related_questions'
  | 'scripts'
  | 'trace'
  | 'warnings'
> & {
  claims: Claim[]
  evidence: Evidence[]
  claim_evidences: ClaimEvidence[]
  consensus: string[]
  controversies: Controversy[]
  unresolved_questions: string[]
  analogy: Analogy
  glossary: GlossaryItem[]
  related_questions: RelatedQuestion[]
  scripts: Record<string, unknown>
  trace: unknown[]
  warnings: string[]
}

// ---- 显式归一化：把 Mock / API 的 unknown JSON 转成上面的 UI 类型 ----
// 每处窄化都有运行时检查，不用 as any / as unknown as 绕过类型系统。

export const DEPTHS = ['beginner', 'advanced', 'professional'] as const
const CONFIDENCES = ['high', 'medium', 'low'] as const
const STATUSES = ['supported', 'partially_supported', 'disputed', 'insufficient'] as const
const RELATIONS = ['supports', 'refutes', 'supplements', 'mentions'] as const
const REVIEW_STATUSES = ['accepted', 'needs_review', 'rejected', 'pending'] as const
const CLAIM_TYPES = ['fact', 'mechanism', 'experience', 'opinion', 'recommendation'] as const
const SOURCE_TYPES = ['zhihu', 'web', 'paper', 'official', 'zhihu_direct_answer'] as const
const CONTENT_TYPES = ['answer_excerpt', 'search_snippet', 'web_snippet', 'summary', 'direct_answer'] as const
const QUESTION_SOURCES = ['llm', 'zhihu_discovery'] as const

export function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}
export function text(v: unknown): string {
  return typeof v === 'string' ? v : ''
}
export function num(v: unknown): number {
  return typeof v === 'number' ? v : 0
}
export function flag(v: unknown): boolean {
  return typeof v === 'boolean' ? v : false
}
export function strings(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((item): item is string => typeof item === 'string') : []
}
export function list<T>(v: unknown, fn: (item: Record<string, unknown>) => T): T[] {
  return Array.isArray(v) ? v.filter(isRecord).map(fn) : []
}
export function oneOf<T extends string>(v: unknown, allowed: readonly T[], fallback: T): T {
  if (typeof v !== 'string') return fallback
  const found = allowed.find((item) => item === v)
  return found === undefined ? fallback : found
}

function asConfidence(v: unknown): Confidence {
  return oneOf(v, CONFIDENCES, 'low')
}
function nullableText(v: unknown): string | null {
  return typeof v === 'string' ? v : null
}

export function normalizeClaim(raw: Record<string, unknown>): Claim {
  return {
    claim_id: text(raw.claim_id),
    claim_text: text(raw.claim_text),
    claim_type: oneOf(raw.claim_type, CLAIM_TYPES, 'fact'),
    explanation: text(raw.explanation),
    topic: text(raw.topic),
    scope: nullableText(raw.scope),
    qualifiers: strings(raw.qualifiers),
    origin_evidence_ids: strings(raw.origin_evidence_ids),
    evidence_ids: strings(raw.evidence_ids),
    model_confidence: asConfidence(raw.model_confidence),
    evidence_status: oneOf(raw.evidence_status, STATUSES, 'insufficient'),
    display_confidence: asConfidence(raw.display_confidence),
    independent_source_count: num(raw.independent_source_count),
    refuting_source_count: num(raw.refuting_source_count),
    controversy: flag(raw.controversy),
    normalized_text: text(raw.normalized_text),
  }
}

export function normalizeEvidence(raw: Record<string, unknown>): Evidence {
  return {
    evidence_id: text(raw.evidence_id),
    source_type: oneOf(raw.source_type, SOURCE_TYPES, 'web'),
    source_name: text(raw.source_name),
    title: text(raw.title),
    url: nullableText(raw.url),
    author: nullableText(raw.author),
    content: text(raw.content),
    content_type: oneOf(raw.content_type, CONTENT_TYPES, 'web_snippet'),
    published_at: nullableText(raw.published_at),
    source_question_id: nullableText(raw.source_question_id),
    credibility: raw.credibility === null ? null : asConfidence(raw.credibility),
    retrieval_channel: text(raw.retrieval_channel),
    retrieval_channels: strings(raw.retrieval_channels),
    normalized_url: nullableText(raw.normalized_url),
    independence_key: text(raw.independence_key),
    raw_metadata: raw.raw_metadata,
  }
}

export function normalizeClaimEvidence(raw: Record<string, unknown>): ClaimEvidence {
  return {
    claim_id: text(raw.claim_id),
    evidence_id: text(raw.evidence_id),
    relation: oneOf(raw.relation, RELATIONS, 'mentions'),
    confidence: typeof raw.confidence === 'number' ? raw.confidence : null,
    rationale: text(raw.rationale),
    evidence_quote: text(raw.evidence_quote),
    review_status: oneOf(raw.review_status, REVIEW_STATUSES, 'pending'),
  }
}

function normalizeViewpoint(raw: Record<string, unknown>): Viewpoint {
  return {
    position: text(raw.position),
    claim_ids: strings(raw.claim_ids),
    evidence_ids: strings(raw.evidence_ids),
  }
}

function normalizeControversy(raw: Record<string, unknown>): Controversy {
  return {
    controversy_id: text(raw.controversy_id),
    title: text(raw.title),
    description: text(raw.description),
    claim_ids: strings(raw.claim_ids),
    evidence_ids: strings(raw.evidence_ids),
    viewpoints: list(raw.viewpoints, normalizeViewpoint),
  }
}

function normalizeGlossaryItem(raw: Record<string, unknown>): GlossaryItem {
  return {
    term: text(raw.term),
    definition: text(raw.definition),
    related_claim_ids: strings(raw.related_claim_ids),
  }
}

function normalizeRelatedQuestion(raw: Record<string, unknown>): RelatedQuestion {
  return {
    question_id: text(raw.question_id),
    question: text(raw.question),
    reason: text(raw.reason),
    source: oneOf(raw.source, QUESTION_SOURCES, 'llm'),
    url: nullableText(raw.url),
  }
}

function normalizeAnalogy(raw: unknown): Analogy {
  const r = isRecord(raw) ? raw : {}
  return {
    title: text(r.title),
    source_domain: text(r.source_domain),
    target_domain: text(r.target_domain),
    explanation: text(r.explanation),
    mappings: list(r.mappings, (item) => ({
      from: text(item.from),
      to: text(item.to),
    })),
    limitations: strings(r.limitations),
    related_claim_ids: strings(r.related_claim_ids),
  }
}

export function normalizePackage(raw: unknown): KnowledgePackage {
  const r = isRecord(raw) ? raw : {}
  return {
    schema_version: text(r.schema_version),
    package_id: text(r.package_id),
    query: text(r.query),
    depth: oneOf(r.depth, DEPTHS, 'beginner'),
    claims: list(r.claims, normalizeClaim),
    evidence: list(r.evidence, normalizeEvidence),
    claim_evidences: list(r.claim_evidences, normalizeClaimEvidence),
    consensus: strings(r.consensus),
    controversies: list(r.controversies, normalizeControversy),
    unresolved_questions: strings(r.unresolved_questions),
    analogy: normalizeAnalogy(r.analogy),
    glossary: list(r.glossary, normalizeGlossaryItem),
    related_questions: list(r.related_questions, normalizeRelatedQuestion),
    scripts: isRecord(r.scripts) ? r.scripts : {},
    trace: Array.isArray(r.trace) ? r.trace : [],
    created_at: text(r.created_at),
    finalized: flag(r.finalized),
    warnings: strings(r.warnings),
    internal_conflicts: num(r.internal_conflicts),
  }
}
