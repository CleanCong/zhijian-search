/**
 * 阶段六 B-1：埋点模块边界单测。
 * 运行：npm run test:events
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  EVENT_NAMES,
  MAX_BATCH,
  MAX_PROPS_BYTES,
  MAX_TEXT_LEN,
  chunk,
  makeSessionId,
  sanitizeProps,
  setEventContext,
  sourceTypeOf,
  toRecord,
  resetAnalytics,
} from '../src/analytics/events'

test('六类事件名锁定，旧名不在白名单', () => {
  assert.deepEqual([...EVENT_NAMES], [
    'question_submitted',
    'explanation_opened',
    'source_viewed',
    'controversy_expanded',
    'followup_submitted',
    'feedback_submitted',
  ])
  assert.equal((EVENT_NAMES as readonly string[]).includes('followup_asked'), false)
})

test('匿名 session_id：随机、带 s- 前缀、不含时间以外的信息', () => {
  const ids = [makeSessionId(), makeSessionId(), makeSessionId()]
  assert.equal(new Set(ids).size, 3)
  ids.forEach((id) => assert.match(id, /^s-[a-z0-9-]+$/i))
  ids.forEach((id) => assert.equal(id.includes('F___Z'), false))
})

test('toRecord：非法事件名返回 null，合法记录带上下文与时间戳', () => {
  resetAnalytics()
  setEventContext({ task_id: 'task_1', package_id: 'kp_1' })
  assert.equal(toRecord({ event: 'followup_asked' as never }), null)
  const record = toRecord({ event: 'question_submitted', props: { depth: 'beginner' } }, 1767225600000)
  assert.ok(record)
  assert.equal(record.event, 'question_submitted')
  assert.equal(record.task_id, 'task_1')
  assert.equal(record.package_id, 'kp_1')
  assert.equal(record.ts, '1767225600000')
  assert.match(record.session_id, /^s-/)
  assert.deepEqual(record.props, { depth: 'beginner' })
})

test('sanitizeProps：丢空值、截断长文本、控制 2KB 体积', () => {
  const props = sanitizeProps({
    keep: 'abc',
    empty: undefined,
    nil: null,
    flag: true,
    text: '字'.repeat(1000),
  })
  assert.equal(props.empty, undefined)
  assert.equal(props.nil, undefined)
  assert.equal(props.keep, 'abc')
  assert.equal(props.flag, true)
  assert.equal((props.text as string).length, MAX_TEXT_LEN)
  const big = sanitizeProps(Object.fromEntries(
    Array.from({ length: 200 }, (_, i) => [`k${i}`, '字'.repeat(100)]),
  ))
  assert.ok(new TextEncoder().encode(JSON.stringify(big)).length <= MAX_PROPS_BYTES)
})

test('chunk：单批最多 20 条，超出分批；21 条拆成 20+1', () => {
  const records = Array.from({ length: 21 }, () =>
    toRecord({ event: 'source_viewed', props: {} })!,
  )
  const batches = chunk(records)
  assert.equal(batches.length, 2)
  assert.equal(batches[0].length, MAX_BATCH)
  assert.equal(batches[1].length, 1)
  assert.equal(chunk([]).length, 0)
})

test('sourceTypeOf：只按域名粗分，非法 URL 归 other', () => {
  assert.equal(sourceTypeOf('https://www.zhihu.com/question/1'), 'zhihu')
  assert.equal(sourceTypeOf('https://www.sohu.com/a/123'), 'sohu')
  assert.equal(sourceTypeOf('https://example.com/a'), 'other')
  assert.equal(sourceTypeOf(undefined), 'other')
  assert.equal(sourceTypeOf('not a url'), 'other')
})

test('resetAnalytics：清空上下文与队列，不残留用户态', () => {
  setEventContext({ task_id: 'task_x', package_id: 'kp_x' })
  resetAnalytics()
  const record = toRecord({ event: 'feedback_submitted', props: {} })!
  assert.equal(record.task_id, '')
  assert.equal(record.package_id, '')
})
