// B-Q1 分析完整性展示（纯函数，便于测试）。
// 三个维度互不混淆：
//   1) 分析完整性 = trace.budget 判定（本文件）
//   2) 证据状态   = claim.evidence_status（STATUS_LABEL，禁止在此重算）
//   3) 展示置信度 = claim.display_confidence（CONFIDENCE_LABEL，禁止当完整性用）
//
// 硬约束：不根据 deferred 重算 evidence_status、不把 pending mentions 当真实关系、
//         不新增 Schema 枚举、不把 display_confidence 当完整性、不隐藏未分析 Claim。

import type { TraceBudget } from '../../types/trace'

/**
 * 分析完整性的四种展示档位。这是 UI 展示档位，不是后端 Schema 枚举——
 * 后端 evidence_status 仍保持 supported/partially_supported/disputed/insufficient 四值不变。
 */
export type Completeness = 'complete' | 'incomplete' | 'not_analyzed' | 'not_selected'

export const COMPLETENESS_LABEL: Record<Completeness, string> = {
  complete: '分析完成',
  incomplete: '分析未完成',
  not_analyzed: '尚未分析',
  not_selected: '未纳入本轮分析',
}

/** 各档位的说明文案：说清「为什么这样标」和「还能不能信」。 */
export const COMPLETENESS_DETAIL: Record<Completeness, string> = {
  complete: '',
  incomplete:
    '已发现部分证据，但还有候选未完成分析，暂不能作为完整调查结论。',
  not_analyzed:
    '本条说法没有分析任何候选，不能显示成「证据不足」，需要补查后再判断。',
  not_selected:
    '本条说法未纳入本轮深度分析，不代表证据不足；原因见分析说明。',
}

/**
 * 判定某条 Claim 的分析完整性。优先级（强信号优先）：
 *   未纳入本轮 > 尚未分析（零候选） > 分析未完成（truncated 且有 deferred） > 分析完成
 *
 * 为什么零分析优先于 deferred：evidence_matcher 里零分析的 Claim 往往同时有 deferred，
 * 若先判 incomplete 会把「一条都没查」弱化成「查了一部分」，仍可能误导。
 *
 * 不接收 evidence_status / display_confidence 作为参数——从签名上杜绝混用两个维度。
 */
export function judgeCompleteness(
  claimId: string,
  budget: TraceBudget | null | undefined,
): Completeness {
  if (!budget) return 'complete'
  if (budget.not_selected_claim_ids.includes(claimId)) return 'not_selected'
  if (budget.claims_without_analysis.includes(claimId)) return 'not_analyzed'
  if (budget.truncated && (budget.per_claim_deferred[claimId] ?? 0) > 0) return 'incomplete'
  return 'complete'
}

/**
 * 组件统一入口：没有可信 budget 时返回 null，组件不渲染任何完整性标注。
 * 这样真实任务 Trace 失败时不会被 judgeCompleteness 的「无 budget → complete」
 * 兜底成「分析完成」，也不会拿 demoBudget 判断真实 Claim。
 */
export function completenessTagFor(
  claimId: string,
  budget: TraceBudget | null | undefined,
): Completeness | null {
  return budget ? judgeCompleteness(claimId, budget) : null
}

/** 该档位下证据状态标签是否仍可展示。
 *  尚未分析 / 未纳入本轮：隐藏状态标签，避免把「没查完」显示成「证据不足」。
 *  分析未完成：保留状态标签（显示已知证据），但旁边必须有分析未完成标注。
 */
export function showsEvidenceStatus(c: Completeness | null): boolean {
  // null = 拿不到可信的完整性快照（真实任务 Trace 失败 / 尚未返回）。
  // 证据状态来自 KnowledgePackage，不是完整性维度，照常可显示。
  return c === null || c === 'complete' || c === 'incomplete'
}

/** 整体预算摘要：给结论区一句诚实说明，不擅自改变任何单条 Claim 的结论。 */
export function budgetSummary(budget: TraceBudget | null | undefined): string {
  if (!budget) return ''
  if (!budget.truncated && budget.deferred === 0) {
    return `本轮分析了 ${budget.analyzed} 对候选，未发生预算截断。`
  }
  return `本轮分析了 ${budget.analyzed} 对候选，跳过 ${budget.deferred} 对（预算截断）。下列标注说明哪些说法尚未查完。`
}

/** Trace 快照的来源状态。真实任务只在 ready 时才持有可信 budget。 */
export type TraceState = 'demo' | 'loading' | 'ready' | 'unavailable'

export const TRACE_UNAVAILABLE_NOTICE =
  '完整性状态暂不可用：未能读取本轮分析记录，暂不判断哪些说法已查完。'

/**
 * 有真实 task_id 时只认 ready 的抓取结果；demo 快照只在演示态使用。
 * loading / unavailable 一律返回 null，杜绝用演示数据判断真实 Claim。
 */
export function effectiveBudget(
  state: TraceState,
  fetched: TraceBudget | null,
  demo: TraceBudget,
): TraceBudget | null {
  if (state === 'ready') return fetched
  if (state === 'demo') return demo
  return null
}

/** 结论区文案：失败态只说「暂不可用」，绝不拿 demo 数字说明真实任务。 */
export function traceNotice(state: TraceState, budget: TraceBudget | null): string {
  if (state === 'unavailable') return TRACE_UNAVAILABLE_NOTICE
  if (state === 'loading') return '正在读取分析完整性状态…'
  return budgetSummary(budget)
}
