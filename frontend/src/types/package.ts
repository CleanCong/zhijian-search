// Mock 阶段的知识包类型，字段与 data/mock/package.json 一一对应。
// 第 6 步接入后端后改为 extends src/types/api.ts 的生成类型。

export type Confidence = 'high' | 'medium' | 'low'
export type EvidenceStatus =
  | 'supported'
  | 'partially_supported'
  | 'disputed'
  | 'unsupported'
export type Relation = 'supports' | 'supplements' | 'refutes'

export interface Claim {
  claim_id: string
  claim_text: string
  claim_type: string
  explanation: string
  topic: string
  scope: string | null
  qualifiers: string[]
  origin_evidence_ids: string[]
  evidence_ids: string[]
  model_confidence: Confidence
  evidence_status: EvidenceStatus
  display_confidence: Confidence
  independent_source_count: number
  refuting_source_count: number
  controversy: boolean
  normalized_text: string
}

export interface Evidence {
  evidence_id: string
  source_type: string
  source_name: string
  title: string
  url: string
  author: string
  content: string
  content_type: string
  published_at: string
  source_question_id: string | null
  credibility: Confidence
  retrieval_channel: string
  retrieval_channels: string[]
  normalized_url: string
  independence_key: string
  raw_metadata: unknown
}

export interface ClaimEvidence {
  claim_id: string
  evidence_id: string
  relation: Relation
  confidence: number
  rationale: string
  evidence_quote: string
  review_status: string
}

export interface Viewpoint {
  position: string
  claim_ids: string[]
  evidence_ids: string[]
}

export interface Controversy {
  controversy_id: string
  title: string
  description: string
  claim_ids: string[]
  evidence_ids: string[]
  viewpoints: Viewpoint[]
}

export interface GlossaryItem {
  term: string
  definition: string
  related_claim_ids: string[]
}

export interface RelatedQuestion {
  question_id: string
  question: string
  reason: string
  source: string
  url: string | null
}

export interface Analogy {
  title: string
  source_domain: string
  target_domain: string
  explanation: string
  mappings: { from: string; to: string }[]
  limitations: string[]
  related_claim_ids: string[]
}

export interface KnowledgePackage {
  schema_version: string
  package_id: string
  query: string
  depth: string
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
  created_at: string
  finalized: boolean
  warnings: string[]
  internal_conflicts: number
}
