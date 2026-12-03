/**
 * B-M2-1b 刷新恢复：task_id 的 URL 读写。
 * 运行：npm run test:task-url
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { readTaskIdFromSearch, writeTaskIdToUrl } from '../src/taskUrl'

test('readTaskIdFromSearch：读带 ? 和不带 ? 的查询串', () => {
  assert.equal(readTaskIdFromSearch('?task_id=abc123'), 'abc123')
  assert.equal(readTaskIdFromSearch('task_id=abc123'), 'abc123')
  assert.equal(readTaskIdFromSearch(''), '')
  assert.equal(readTaskIdFromSearch('?foo=bar'), '')
})

test('readTaskIdFromSearch：与其他参数共存', () => {
  assert.equal(readTaskIdFromSearch('?demo=display&task_id=t999'), 't999')
  assert.equal(readTaskIdFromSearch('?task_id=t1&demo=display'), 't1')
})

test('readTaskIdFromSearch：编码后的值正确解码', () => {
  assert.equal(readTaskIdFromSearch('?task_id=a%2Fb'), 'a/b')
})

test('writeTaskIdToUrl：写入 task_id 并保留其他参数', () => {
  const result = writeTaskIdToUrl('task_001', '?demo=display')
  assert.match(result, /task_id=task_001/)
  assert.match(result, /demo=display/)
})

test('writeTaskIdToUrl：空 id 删除参数', () => {
  const result = writeTaskIdToUrl('', '?task_id=old&demo=display')
  assert.ok(!result.includes('task_id'))
  assert.match(result, /demo=display/)
})

test('往返一致：写入后能读回同一个 id', () => {
  const search = writeTaskIdToUrl('task_xyz', '')
  assert.equal(readTaskIdFromSearch(search), 'task_xyz')
})
