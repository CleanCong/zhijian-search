import type { Claim, Evidence } from '../../types/package'

/**
 * M3 展示层：grounding 三分类的呈现规则。
 *
 * 边界（来自 M3-任务分工-B.md）：
 * - 分类由后端 C 判定，这里**不判定、不生成**，只按传入的 grounding 值选择呈现方式；
 * - 未知值一律按 unknown 呈现，绝不默认成「有依据」——宁可保守，不能把推断/未知说成事实；
 * - evidence / inference / unknown 必须一眼可分辨；
 * - inference 不能被误读为已证实的事实，unknown 必须明说「当前知识包无法回答」。
 */

export type Grounding = 'evidence' | 'inference' | 'unknown'

/** 与后端追问响应对齐的展示输入形状。不依赖生成物 api.ts（那是 C 的类型，等接口实现后再接）。 */
export interface AnswerDisplayData {
  answer: string
  grounding: string
  evidence_ids: string[]
  claim_ids: string[]
  request_id?: string
}

export interface GroundingPresentation {
  label: string
  /** 一句话说明，随标签展示，避免用户只看颜色猜含义 */
  note: string
  /** 样式类后缀，对应 .grounding-evidence / .grounding-inference / .grounding-unknown */
  className: string
}

export const GROUNDING_PRESENTATION: Record<Grounding, GroundingPresentation> = {
  evidence: {
    label: '有依据',
    note: '答案由当前知识包内的证据直接支持',
    className: 'evidence',
  },
  inference: {
    label: '推断',
    note: '基于包内材料的合理推断，不是原文结论',
    className: 'inference',
  },
  unknown: {
    label: '暂无依据',
    note: '当前知识包无法回答',
    className: 'unknown',
  },
}

/** 推断的固定警示语：与答案正文分开呈现，防止被当成事实引用。 */
export const INFERENCE_WARNING = '这是基于已有材料的推断，不是已证实的事实。'

/** 未知的固定说明：诚实承认知识包边界，不编造、不引导重新检索。 */
export const UNKNOWN_NOTICE = '当前知识包没有足够依据回答这个问题。'

export function isGrounding(value: string): value is Grounding {
  return value === 'evidence' || value === 'inference' || value === 'unknown'
}

/**
 * 把后端传来的 grounding 值映射到呈现规则。
 * 未知/空值 → unknown（保守默认），不能显示成「有依据」。
 */
export function presentationFor(value: string | null | undefined): GroundingPresentation {
  const key: Grounding = value && isGrounding(value) ? value : 'unknown'
  return GROUNDING_PRESENTATION[key]
}

export interface AnswerEvidence {
  item: Evidence
  quote: string
}

/**
 * 按后端给的 evidence_ids 从「当前包内」材料里取可展示证据。
 * 只做本地查表，**不触发任何检索**；ID 不存在就跳过，不伪造来源。
 */
export function resolveAnswerEvidence(
  ids: string[],
  evidence: Evidence[],
  quotes: Record<string, string> = {},
): AnswerEvidence[] {
  const byId = new Map(evidence.map((item) => [item.evidence_id, item]))
  const seen = new Set<string>()
  const result: AnswerEvidence[] = []
  for (const id of ids) {
    const item = byId.get(id)
    if (!item || seen.has(id)) continue
    seen.add(id)
    result.push({ item, quote: quotes[id] ?? '' })
  }
  return result
}

/** 按 claim_ids 从当前包内取主张文本。同样是本地查表，不检索。 */
export function resolveAnswerClaims(ids: string[], claims: Claim[]): Claim[] {
  const byId = new Map(claims.map((item) => [item.claim_id, item]))
  const seen = new Set<string>()
  const result: Claim[] = []
  for (const id of ids) {
    const item = byId.get(id)
    if (!item || seen.has(id)) continue
    seen.add(id)
    result.push(item)
  }
  return result
}
