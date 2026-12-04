/**
 * M3 交互边界测试：五类可点开交互 + 追问开关 + 不自行生成答案/不触发新任务。
 * 运行：npm run test:m3
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { parseAskAnswer } from '../src/api/dialogue'

function source(path: string): string {
  return readFileSync(path, 'utf8')
}

test('追问响应按冻结契约解析：三种 grounding 与 ID 列表原样保留', () => {
  for (const grounding of ['evidence', 'inference', 'unknown']) {
    const parsed = parseAskAnswer({
      answer: '回答文本',
      grounding,
      evidence_ids: ['e1'],
      claim_ids: ['c1'],
    })
    assert.equal(parsed.answer, '回答文本')
    assert.equal(parsed.grounding, grounding)
    assert.deepEqual(parsed.evidence_ids, ['e1'])
    assert.deepEqual(parsed.claim_ids, ['c1'])
    assert.equal(parsed.placeholder, false)
  }
})

test('旧占位 answer 是对象时拒绝解析，不把 [object Object] 展示成答案', () => {
  assert.throws(
    () => parseAskAnswer({ answer: { text: '占位' }, grounding: 'unknown' }),
    (error: unknown) =>
      error instanceof Error && error.name === 'ApiError' && 'code' in error && error.code === 'INVALID_RESPONSE',
  )
})

test('grounding 非法或缺失一律降级 unknown，绝不默认成有依据', () => {
  for (const grounding of ['supports', 'EVIDENCE', '', null, undefined]) {
    assert.equal(parseAskAnswer({ answer: '文本', grounding }).grounding, 'unknown')
  }
})

test('ID 列表不是数组时取空列表，不伪造来源', () => {
  const parsed = parseAskAnswer({ answer: '文本', grounding: 'evidence', evidence_ids: 'e1', claim_ids: null })
  assert.deepEqual(parsed.evidence_ids, [])
  assert.deepEqual(parsed.claim_ids, [])
})

test('后端占位标记被保留，UI 不能当真实答案展示', () => {
  const parsed = parseAskAnswer({ answer: '尚未接入', grounding: 'unknown', placeholder: true })
  assert.equal(parsed.placeholder, true)
})

const questionPanel = source('src/components/knowledge/QuestionPanel.tsx')
const knowledgePanel = source('src/components/knowledge/KnowledgePanel.tsx')

test('功能开关关闭时先返回提示，不调用追问 API', () => {
  const guard = questionPanel.indexOf('if (!enabled)')
  const call = questionPanel.indexOf('askQuestion(')
  assert.ok(guard > 0 && call > guard, '开关判断必须早于 API 调用')
  assert.match(knowledgePanel, /useState\(false\)/)
  assert.match(knowledgePanel, /features\?\.dialogue === true/)
})

test('后端占位响应不进入答案渲染分支', () => {
  assert.match(questionPanel, /if \(data\.placeholder\)/)
  assert.ok(
    questionPanel.indexOf('if (data.placeholder)') < questionPanel.indexOf('setAnswer(data)'),
    '占位判断必须早于 setAnswer',
  )
})

test('追问与关联问题不创建新检索任务', () => {
  for (const code of [questionPanel, knowledgePanel]) {
    assert.equal(/createGeneration|newTask|POST \/generations/.test(code), false)
  }
  assert.match(knowledgePanel, /setPrefill\(\{ question: item\.question/)
})

test('来源 URL 是纯跳转：有 href、新窗口打开，不挂 onClick', () => {
  const claimCard = source('src/components/knowledge/ClaimCard.tsx')
  const controversy = source('src/components/knowledge/ControversyPanel.tsx')
  const answerView = source('src/components/knowledge/AnswerView.tsx')
  for (const code of [claimCard, controversy, answerView, knowledgePanel]) {
    assert.match(code, /target="_blank"\s+rel="noreferrer"/)
    assert.equal(/<a[^>]*onClick/.test(code), false)
  }
})

test('证据可点开看原文：来源项渲染 content 详情', () => {
  const claimCard = source('src/components/knowledge/ClaimCard.tsx')
  assert.match(claimCard, /className="source-raw"/)
  assert.match(claimCard, /\{item\.content\}/)
})

test('术语可点开，关联说法只从当前包内按 ID 查表', () => {
  const glossary = source('src/components/knowledge/GlossaryList.tsx')
  assert.match(glossary, /related_claim_ids/)
  assert.match(glossary, /claimById\.get\(id\)/)
  assert.match(glossary, /aria-expanded=\{open\}/)
})

test('争议可点开看不同观点，双方观点都保留', () => {
  const controversy = source('src/components/knowledge/ControversyPanel.tsx')
  assert.match(controversy, /className="controversy-toggle"/)
  assert.match(controversy, /viewpoint-toggle/)
  assert.match(controversy, /controversy\.viewpoints\.map/)
})

test('类比连同 limitations 一起展示，不隐藏边界', () => {
  const analogy = source('src/components/knowledge/AnalogyPanel.tsx')
  assert.match(analogy, /analogy-limitations/)
  assert.match(analogy, /analogy\.limitations/)
  assert.match(analogy, /这个类比在哪里不成立/)
})

test('三类 grounding 样式独立：推断虚框 + 赭石，未知中性色', () => {
  const css = source('src/styles/knowledge.css')
  for (const name of ['evidence', 'inference', 'unknown']) {
    assert.match(css, new RegExp(`\\.grounding-${name}\\s*\\{`))
  }
  const inference = css.slice(css.indexOf('.grounding-inference'), css.indexOf('.grounding-unknown'))
  assert.match(inference, /dashed var\(--signal\)/)
  const unknown = css.slice(css.indexOf('.grounding-unknown'), css.indexOf('.grounding-unknown') + 160)
  assert.equal(/var\(--accent\)|var\(--signal\)/.test(unknown), false)
})
