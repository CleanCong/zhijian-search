/**
 * B2-2 展示遗漏测试：全部 Claim / 全部争议可查看，低可信折叠而不删除。
 * 运行：npm run test:display
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  STATUS_LABEL,
  allControversies,
  displayClaims,
} from '../src/components/knowledge/utils'
import { normalizePackage } from '../src/types/package'

const pkg = normalizePackage({
  claims: [
    { claim_id: 'c1', claim_text: '有支持', evidence_status: 'supported', display_confidence: 'high' },
    { claim_id: 'c2', claim_text: '部分支持', evidence_status: 'partially_supported', display_confidence: 'medium' },
    { claim_id: 'c3', claim_text: '有争议', evidence_status: 'disputed', display_confidence: 'high' },
    { claim_id: 'c4', claim_text: '证据不足的孤儿主张', evidence_status: 'insufficient', display_confidence: 'low' },
  ],
  controversies: [
    { controversy_id: 'x1', title: '争议一', claim_ids: ['c3'] },
    { controversy_id: 'x2', title: '争议二', claim_ids: [] },
    { controversy_id: 'x3', title: '争议三', claim_ids: [] },
  ],
})

test('全部 Claim 都在，不因低可信被过滤掉', () => {
  const items = displayClaims(pkg)
  assert.equal(items.length, pkg.claims.length)
  assert.deepEqual(items.map((item) => item.claim.claim_id), ['c1', 'c2', 'c3', 'c4'])
})

test('低可信只折叠不删除，且不改变原始顺序', () => {
  const items = displayClaims(pkg)
  assert.deepEqual(items.map((item) => item.collapsed), [false, false, false, true])
  assert.equal(items[3].claim.claim_text, '证据不足的孤儿主张')
})

test('孤儿低可信（没被任何争议引用）仍然可见', () => {
  const referenced = new Set(pkg.controversies.flatMap((item) => item.claim_ids))
  assert.equal(referenced.has('c4'), false)
  assert.equal(displayClaims(pkg).some((item) => item.claim.claim_id === 'c4'), true)
})

test('全部争议都返回，不再只取第一条', () => {
  assert.deepEqual(
    allControversies(pkg).map((item) => item.controversy_id),
    ['x1', 'x2', 'x3'],
  )
})

test('四种证据状态有各自标签，insufficient 不等于分析未完成', () => {
  assert.deepEqual(Object.keys(STATUS_LABEL).sort(), [
    'disputed',
    'insufficient',
    'partially_supported',
    'supported',
  ])
  assert.equal(new Set(Object.values(STATUS_LABEL)).size, 4)
  assert.equal(STATUS_LABEL.insufficient, '证据不足')
})

test('展示层不修改知识包的 Claim 状态', () => {
  const before = pkg.claims.map((claim) => claim.evidence_status)
  displayClaims(pkg)
  assert.deepEqual(pkg.claims.map((claim) => claim.evidence_status), before)
})
