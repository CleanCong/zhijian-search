// 执行轨迹的前端类型。
// trace 接口在 OpenAPI 里是 unknown（C 的 ok() 未声明 response_model），
// 因此这里按接口契约清单第六之二节手工声明，并用运行时检查做归一化。
// 注意：这些字段是「分析完整性」维度，与 evidence_status（证据状态）完全独立。

import { isRecord, strings } from './package'

export interface TraceBudget {
  analyzed: number
  deferred: number
  truncated: boolean
  per_claim_analyzed: Record<string, number>
  per_claim_deferred: Record<string, number>
  claims_without_analysis: string[]
  /** A-Q1-a 输出的「未入选本轮」Claim；契约六-2 尚未列入，故向前兼容多个候选键。 */
  not_selected_claim_ids: string[]
  failed: boolean
  errors: string[]
}

function intMap(v: unknown): Record<string, number> {
  if (!isRecord(v)) return {}
  const out: Record<string, number> = {}
  for (const [key, value] of Object.entries(v)) {
    if (typeof value === 'number' && Number.isFinite(value)) out[key] = value
  }
  return out
}

/** 把 trace.budget（unknown JSON）归一化成 TraceBudget，缺失字段给安全的零值。 */
export function normalizeBudget(raw: unknown): TraceBudget {
  const r = isRecord(raw) ? raw : {}
  const rawNotSelected = r.not_selected_claim_ids ?? r.claims_not_selected ?? r.excluded_claim_ids
  return {
    analyzed: typeof r.analyzed === 'number' ? r.analyzed : 0,
    deferred: typeof r.deferred === 'number' ? r.deferred : 0,
    truncated: r.truncated === true,
    per_claim_analyzed: intMap(r.per_claim_analyzed),
    per_claim_deferred: intMap(r.per_claim_deferred),
    claims_without_analysis: strings(r.claims_without_analysis),
    not_selected_claim_ids: strings(rawNotSelected),
    failed: r.failed === true,
    errors: strings(r.errors),
  }
}
