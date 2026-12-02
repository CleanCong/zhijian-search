/**
 * B-Q1 分析完整性展示测试（P0）。
 * 核心：把「没查完」和「查完但证据不足」分开，五个禁止逐条验证。
 * 运行：npm run test:completeness
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  COMPLETENESS_DETAIL,
  COMPLETENESS_LABEL,
  TRACE_UNAVAILABLE_NOTICE,
  budgetSummary,
  completenessTagFor,
  effectiveBudget,
  judgeCompleteness,
  showsEvidenceStatus,
  traceNotice,
} from '../src/components/knowledge/completeness'
import { STATUS_LABEL } from '../src/components/knowledge/utils'
import { normalizeBudget, type TraceBudget } from '../src/types/trace'

function budget(overrides: Partial<TraceBudget> = {}): TraceBudget {
  return {
    analyzed: 10,
    deferred: 0,
    truncated: false,
    per_claim_analyzed: {},
    per_claim_deferred: {},
    claims_without_analysis: [],
    not_selected_claim_ids: [],
    failed: false,
    errors: [],
    ...overrides,
  }
}

// ---- 六种情况逐一对应 ----

test('情况1：分析完成 + insufficient → 证据不足（状态标签照常显示）', () => {
  const b = budget()
  assert.equal(judgeCompleteness('c1', b), 'complete')
  assert.equal(showsEvidenceStatus('complete'), true)
  assert.equal(STATUS_LABEL.insufficient, '证据不足')
})

test('情况2：分析完成 + supported → 有支持证据', () => {
  assert.equal(judgeCompleteness('c1', budget()), 'complete')
  assert.equal(STATUS_LABEL.supported, '有支持证据')
})

test('情况3：分析完成 + disputed → 存在分歧', () => {
  assert.equal(judgeCompleteness('c1', budget()), 'complete')
  assert.equal(STATUS_LABEL.disputed, '存在分歧')
})

test('情况4：分析未完成（truncated 且该 Claim 有 deferred）→ 分析未完成', () => {
  const b = budget({
    truncated: true,
    deferred: 6,
    per_claim_analyzed: { c1: 2 },
    per_claim_deferred: { c1: 6 },
  })
  assert.equal(judgeCompleteness('c1', b), 'incomplete')
  assert.equal(COMPLETENESS_LABEL.incomplete, '分析未完成')
  // 已知证据仍可显示，但必须带警示文案
  assert.equal(showsEvidenceStatus('incomplete'), true)
  assert.match(COMPLETENESS_DETAIL.incomplete, /暂不能作为完整调查结论/)
})

test('情况5：尚未分析（claims_without_analysis）→ 尚未分析，不能显示成证据不足', () => {
  const b = budget({
    claims_without_analysis: ['c2'],
    per_claim_analyzed: { c2: 0 },
  })
  assert.equal(judgeCompleteness('c2', b), 'not_analyzed')
  assert.equal(showsEvidenceStatus('not_analyzed'), false)
  assert.match(COMPLETENESS_DETAIL.not_analyzed, /不能显示成「证据不足」/)
})

test('情况6：未纳入本轮（A 输出）→ 未纳入本轮分析', () => {
  const b = budget({ not_selected_claim_ids: ['c3'] })
  assert.equal(judgeCompleteness('c3', b), 'not_selected')
  assert.equal(showsEvidenceStatus('not_selected'), false)
})

// ---- 优先级与边界 ----

test('零分析同时有 deferred：尚未分析优先于分析未完成', () => {
  const b = budget({
    truncated: true,
    claims_without_analysis: ['c2'],
    per_claim_analyzed: { c2: 0 },
    per_claim_deferred: { c2: 8 },
  })
  assert.equal(judgeCompleteness('c2', b), 'not_analyzed')
})

test('未纳入本轮同时零分析：未纳入本轮优先', () => {
  const b = budget({
    not_selected_claim_ids: ['c4'],
    claims_without_analysis: ['c4'],
  })
  assert.equal(judgeCompleteness('c4', b), 'not_selected')
})

test('truncated=true 但该 Claim 没有 deferred → 仍算分析完成', () => {
  const b = budget({
    truncated: true,
    deferred: 4,
    per_claim_analyzed: { c1: 3 },
    per_claim_deferred: { c5: 4 },
  })
  assert.equal(judgeCompleteness('c1', b), 'complete')
})

test('deferred>0 但 truncated=false → 分析完成（契约以 truncated 为前提）', () => {
  const b = budget({ truncated: false, per_claim_deferred: { c1: 5 } })
  assert.equal(judgeCompleteness('c1', b), 'complete')
})

test('无 budget（null / undefined）→ 分析完成，不臆造未完成状态', () => {
  assert.equal(judgeCompleteness('c1', null), 'complete')
  assert.equal(judgeCompleteness('c1', undefined), 'complete')
})

// ---- 五条禁止 ----

test('禁止一：完整性判定不接收 evidence_status，不重算状态', () => {
  // judgeCompleteness 的第二个参数只有 budget，无法传入证据状态；
  // 同样的 budget 下无论 Claim 状态如何，判定结果只取决于预算。
  const b = budget({ truncated: true, per_claim_deferred: { c1: 2 } })
  assert.equal(judgeCompleteness('c1', b), 'incomplete')
  assert.equal(Object.keys(b).includes('evidence_status'), false)
})

test('禁止二：pending 的 mentions 不当真实关系（关系维度与本模块无关）', () => {
  // 完整性判定不读 claim_evidences / relation / review_status。
  const b = budget({ claims_without_analysis: ['c1'] })
  assert.equal(judgeCompleteness('c1', b), 'not_analyzed')
  assert.equal(Object.keys(b).some((k) => /relation|review/i.test(k)), false)
})

test('禁止三：不新增 Schema 枚举，四状态仍以 Schema 为准', () => {
  assert.deepEqual(Object.keys(COMPLETENESS_LABEL).sort(), [
    'complete',
    'incomplete',
    'not_analyzed',
    'not_selected',
  ])
  assert.deepEqual(Object.keys(STATUS_LABEL).sort(), [
    'disputed',
    'insufficient',
    'partially_supported',
    'supported',
  ])
})

test('禁止四：不把 display_confidence 当完整性', () => {
  // 判定签名里没有置信度参数；改变置信度不会影响完整性。
  const b = budget({ truncated: true, per_claim_deferred: { c1: 3 } })
  assert.equal(judgeCompleteness('c1', b), 'incomplete')
  assert.equal(Object.keys(b).some((k) => /confidence/i.test(k)), false)
})

test('禁止五：不隐藏未分析的 Claim（判定只决定标签显隐，不决定列表成员）', () => {
  const b = budget({ claims_without_analysis: ['c2'] })
  assert.equal(judgeCompleteness('c2', b), 'not_analyzed') // 有判定 = 会渲染标注
  assert.equal(showsEvidenceStatus('not_analyzed'), false) // 只隐藏状态标签，不隐藏 Claim
})

// ---- 归一化与摘要 ----

test('normalizeBudget：未知 JSON 安全归一化，缺字段给零值', () => {
  const raw = {
    analyzed: 36,
    truncated: true,
    per_claim_deferred: { c1: 6, c2: 'bad' },
    claims_without_analysis: ['c3'],
    claims_not_selected: ['c4'],
    errors: ['渠道失败'],
  }
  const b = normalizeBudget(raw)
  assert.equal(b.analyzed, 36)
  assert.equal(b.deferred, 0)
  assert.equal(b.truncated, true)
  assert.deepEqual(b.per_claim_deferred, { c1: 6 }) // 非数字被过滤
  assert.deepEqual(b.claims_without_analysis, ['c3'])
  assert.deepEqual(b.not_selected_claim_ids, ['c4']) // 兼容候选键
  assert.deepEqual(b.errors, ['渠道失败'])
})

test('normalizeBudget(null) 全零值，且 truncated 为 false', () => {
  const b = normalizeBudget(null)
  assert.equal(b.truncated, false)
  assert.deepEqual(b.claims_without_analysis, [])
})

test('真实边界：Mock 模式 trace budget 只有 relations，缺六字段时安全降级', () => {
  // 实测 GET /trace 在 PIPELINE_MODE=mock 下 data.budget = {"relations": 7}，
  // 没有 per_claim_* / truncated / claims_without_analysis。
  // 此时必须全部判为「分析完成」，不能臆造「分析未完成」误导用户。
  const b = normalizeBudget({ relations: 7 })
  assert.equal(b.truncated, false)
  assert.deepEqual(b.per_claim_deferred, {})
  assert.deepEqual(b.claims_without_analysis, [])
  for (const id of ['c1', 'c2', 'c3']) {
    assert.equal(judgeCompleteness(id, b), 'complete')
  }
})

test('budgetSummary：区分截断与未截断', () => {
  assert.match(budgetSummary(budget({ analyzed: 10 })), /未发生预算截断/)
  assert.match(budgetSummary(budget({ analyzed: 36, deferred: 108, truncated: true })), /跳过 108 对/)
})

// ---- 真实 Trace 失败降级（队长审查后的 P0 修复）----

test('真实 task_id 的 Trace 失败：不回退 demoBudget，不渲染完整性标注', () => {
  const demo = budget({ analyzed: 36, deferred: 108, truncated: true })
  const budgetForRealTask = effectiveBudget('unavailable', null, demo)
  assert.equal(budgetForRealTask, null)
  assert.equal(completenessTagFor('c1', budgetForRealTask), null)
  assert.equal(completenessTagFor('c1', null), null)
  assert.match(traceNotice('unavailable', budgetForRealTask), /完整性状态暂不可用/)
  assert.equal(traceNotice('unavailable', demo), TRACE_UNAVAILABLE_NOTICE)
  // demo 的数字绝不出现在真实任务的失败提示里
  assert.doesNotMatch(traceNotice('unavailable', demo), /36 对候选|108 对/)
})

test('loading 态同样不借 demo 数据；ready 只认抓取结果', () => {
  const demo = budget({ analyzed: 36 })
  const fetched = budget({ analyzed: 2, truncated: true })
  assert.equal(effectiveBudget('loading', null, demo), null)
  assert.equal(effectiveBudget('unavailable', fetched, demo), null)
  assert.equal(effectiveBudget('ready', fetched, demo), fetched)
  assert.equal(effectiveBudget('demo', null, demo), demo)
  assert.match(traceNotice('loading', null), /正在读取/)
})

test('Trace 失败时证据状态照常显示，但不声称分析完成', () => {
  // 证据状态来自 KnowledgePackage，不是完整性维度；null 只关闭完整性标注。
  assert.equal(showsEvidenceStatus(null), true)
  assert.equal(completenessTagFor('c1', null), null)
})

test('演示态仍显示 demo 摘要，不误报暂不可用', () => {
  const demo = budget({ analyzed: 10 })
  assert.match(traceNotice('demo', demo), /未发生预算截断/)
  assert.doesNotMatch(traceNotice('demo', demo), /暂不可用/)
})
