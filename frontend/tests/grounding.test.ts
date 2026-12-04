/**
 * M3 展示层边界测试：三种 grounding 一眼可分辨、推断不像事实、未知诚实说明。
 * 运行：npm run test:grounding
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import {
  GROUNDING_PRESENTATION,
  INFERENCE_WARNING,
  UNKNOWN_NOTICE,
  isGrounding,
  presentationFor,
  resolveAnswerClaims,
  resolveAnswerEvidence,
} from '../src/components/knowledge/grounding'

test('三种 grounding 标签、说明、样式类都互不相同', () => {
  const values = Object.values(GROUNDING_PRESENTATION)
  assert.equal(new Set(values.map((v) => v.label)).size, 3)
  assert.equal(new Set(values.map((v) => v.note)).size, 3)
  assert.equal(new Set(values.map((v) => v.className)).size, 3)
  assert.deepEqual(Object.keys(GROUNDING_PRESENTATION).sort(), ['evidence', 'inference', 'unknown'])
})

test('evidence 是有依据，inference 明确不是原文结论', () => {
  assert.equal(GROUNDING_PRESENTATION.evidence.label, '有依据')
  assert.equal(GROUNDING_PRESENTATION.inference.label, '推断')
  assert.match(GROUNDING_PRESENTATION.inference.note, /不是原文/)
  assert.match(INFERENCE_WARNING, /不是已证实的事实/)
})

test('unknown 诚实说明当前知识包无法回答', () => {
  assert.equal(GROUNDING_PRESENTATION.unknown.label, '暂无依据')
  assert.match(GROUNDING_PRESENTATION.unknown.note, /无法回答/)
  assert.match(UNKNOWN_NOTICE, /当前知识包没有足够依据/)
})

test('未知或空 grounding 一律兜底为 unknown，绝不默认成有依据', () => {
  for (const value of ['', 'supports', 'EVIDENCE', null, undefined]) {
    assert.equal(presentationFor(value).label, '暂无依据', `value=${String(value)}`)
  }
  assert.equal(presentationFor('evidence').label, '有依据')
  assert.equal(presentationFor('inference').label, '推断')
  assert.equal(presentationFor('unknown').label, '暂无依据')
})

test('isGrounding 只认三个契约值', () => {
  assert.equal(isGrounding('evidence'), true)
  assert.equal(isGrounding('inference'), true)
  assert.equal(isGrounding('unknown'), true)
  assert.equal(isGrounding('partial'), false)
})

const evidence = [
  { evidence_id: 'e1', title: '证据一' },
  { evidence_id: 'e2', title: '证据二' },
] as never
const claims = [
  { claim_id: 'c1', claim_text: '主张一' },
  { claim_id: 'c2', claim_text: '主张二' },
] as never

test('证据只从当前包内取，ID 不存在则跳过，重复 ID 去重', () => {
  const resolved = resolveAnswerEvidence(['e1', 'missing', 'e1', 'e2'], evidence, { e1: '原文片段' })
  assert.deepEqual(resolved.map((r) => r.item.evidence_id), ['e1', 'e2'])
  assert.equal(resolved[0].quote, '原文片段')
  assert.equal(resolved[1].quote, '')
})

test('主张只从当前包内取，不伪造', () => {
  const resolved = resolveAnswerClaims(['c2', 'nope', 'c2'], claims)
  assert.deepEqual(resolved.map((c) => c.claim_id), ['c2'])
})

test('答案展示组件不主动检索、不生成答案：源码里没有请求调用与点击回调', () => {
  // 测试脚本在 frontend/ 下运行（见 package.json 的 test:grounding）
  const source = readFileSync('src/components/knowledge/AnswerView.tsx', 'utf8')
  assert.equal(/askQuestion|fetch\(|\brequest\(/.test(source), false)
  assert.equal(/\bonClick\s*=/.test(source), false)
  // 来源链接只用 href + target=_blank，没有额外行为
  assert.match(source, /target="_blank" rel="noreferrer"/)
})
