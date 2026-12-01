/**
 * B2-1 展示语义测试：来源不能伪装成关系判断。
 * 运行：npm run test:source
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { getClaimEvidence } from '../src/components/knowledge/utils'
import {
  normalizeClaim,
  normalizeClaimEvidence,
  normalizeEvidence,
} from '../src/types/package'

const evidence = (id: string) =>
  normalizeEvidence({ evidence_id: id, title: `材料 ${id}`, source_name: '知乎' })

const claim = (origin: string[] = [], ids: string[] = []) =>
  normalizeClaim({
    claim_id: 'c1',
    claim_text: '测试主张',
    origin_evidence_ids: origin,
    evidence_ids: ids,
  })

const link = (id: string, relation: string, reviewStatus = 'accepted') =>
  normalizeClaimEvidence({
    claim_id: 'c1',
    evidence_id: id,
    relation,
    review_status: reviewStatus,
    evidence_quote: '原文摘录',
  })

test('四种真实关系只在 accepted 记录上展示', () => {
  const cases = [
    ['supports', '支持'],
    ['supplements', '补充'],
    ['refutes', '反驳'],
    ['mentions', '仅提及'],
  ] as const
  for (const [relation, label] of cases) {
    const sources = getClaimEvidence(
      claim(['e1']),
      [evidence('e1')],
      [link('e1', relation)],
    )
    assert.equal(sources.length, 1)
    assert.equal(sources[0].kind, 'relation')
    assert.equal(sources[0].relation, relation)
    assert.equal(sources[0].label, label)
  }
})

test('pending 的 mentions 是占位，显示待判断而不是仅提及', () => {
  const sources = getClaimEvidence(
    claim(['e1']),
    [evidence('e1')],
    [link('e1', 'mentions', 'pending')],
  )
  assert.equal(sources[0].kind, 'pending')
  assert.equal(sources[0].relation, null)
  assert.equal(sources[0].label, '待判断')
})

test('origin_evidence_ids 显示为抽取来源，不默认成补充证据', () => {
  const sources = getClaimEvidence(claim(['e1']), [evidence('e1')], [])
  assert.equal(sources.length, 1)
  assert.equal(sources[0].kind, 'origin')
  assert.equal(sources[0].relation, null)
  assert.equal(sources[0].label, '抽取来源')
})

test('在 evidence_ids 里但没有采信关系时显示关系尚未判定', () => {
  const sources = getClaimEvidence(claim([], ['e1']), [evidence('e1')], [])
  assert.equal(sources[0].kind, 'unjudged')
  assert.equal(sources[0].label, '关系尚未判定')
})

test('非 accepted 且非 pending 的记录不算真实关系', () => {
  for (const status of ['needs_review', 'rejected']) {
    const sources = getClaimEvidence(
      claim(['e1']),
      [evidence('e1')],
      [link('e1', 'supports', status)],
    )
    assert.equal(sources[0].kind, 'unjudged')
    assert.equal(sources[0].relation, null)
  }
})

test('同一条 Evidence 不重复展示，且 accepted 优先于 origin', () => {
  const sources = getClaimEvidence(
    claim(['e1', 'e1'], ['e1']),
    [evidence('e1')],
    [link('e1', 'refutes'), link('e1', 'mentions', 'pending')],
  )
  assert.equal(sources.length, 1)
  assert.equal(sources[0].kind, 'relation')
  assert.equal(sources[0].label, '反驳')
})

test('pending 优先于 origin，但低于 accepted', () => {
  const sources = getClaimEvidence(
    claim(['e1']),
    [evidence('e1')],
    [link('e1', 'mentions', 'pending')],
  )
  assert.equal(sources[0].kind, 'pending')
})

test('引用了不存在的 Evidence 时跳过，不产生空来源', () => {
  const sources = getClaimEvidence(claim(['e-missing']), [evidence('e1')], [])
  assert.equal(sources.length, 0)
})

test('来源数量只表示材料条数，不代表支持证据数', () => {
  const sources = getClaimEvidence(
    claim(['e1', 'e2'], ['e2']),
    [evidence('e1'), evidence('e2')],
    [link('e2', 'supports')],
  )
  assert.equal(sources.length, 2)
  assert.equal(sources.filter((s) => s.kind === 'relation').length, 1)
  assert.equal(sources.filter((s) => s.kind === 'origin').length, 1)
})
