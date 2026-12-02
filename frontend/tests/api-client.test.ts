/**
 * B2-4 API Client 健壮性测试。
 * 七种必测：非 2xx / JSON 错误 / 非 JSON / 网络失败 / 超时 / data 为空 / request_id 追踪。
 * 运行：npm run test:client
 */
import { afterEach, test } from 'node:test'
import assert from 'node:assert/strict'

import { ApiError, isRetryable, request, requestIdOf } from '../src/api/client'

const originalFetch = globalThis.fetch

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response
}

function badJsonResponse(status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      throw new SyntaxError('not json')
    },
  } as Response
}

function expectApiError(
  predicate: (error: ApiError) => boolean,
): (error: unknown) => boolean {
  return (error: unknown) => {
    assert.ok(error instanceof ApiError, `应为 ApiError，实际为 ${String(error)}`)
    assert.equal(predicate(error), true)
    return true
  }
}

afterEach(() => {
  globalThis.fetch = originalFetch
})

test('成功响应：返回 data，且 BASE 仍为 /api/v1', async () => {
  let seenUrl = ''
  globalThis.fetch = async (input) => {
    seenUrl = String(input)
    return jsonResponse({
      success: true,
      data: { task_id: 't1' },
      error: null,
      request_id: 'rid-ok',
    })
  }

  const data = await request<{ task_id: string }>('/generations', { method: 'POST' })
  assert.equal(seenUrl, '/api/v1/generations')
  assert.deepEqual(data, { task_id: 't1' })
})

test('HTTP 非 2xx：失败不被当成功，保留状态码、错误码与 request_id', async () => {
  globalThis.fetch = async () =>
    jsonResponse(
      {
        success: true, // 即使响应体伪装成成功也无效
        data: { bad: true },
        error: { code: 'LLM_FAILED', message: 'llm down', retryable: true },
        request_id: 'rid-http',
      },
      503,
    )

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => {
      assert.equal(error.kind, 'http')
      assert.equal(error.status, 503)
      assert.equal(error.code, 'LLM_FAILED')
      assert.equal(error.retryable, true)
      assert.equal(requestIdOf(error), 'rid-http')
      assert.match(error.message, /模型服务暂时不可用/)
      return true
    }),
  )
})

test('HTTP 404 且响应不是 JSON：仍报 http，按状态码判定不可重试', async () => {
  globalThis.fetch = async () => badJsonResponse(404)

  await assert.rejects(
    () => request('/missing'),
    expectApiError((error) => {
      assert.equal(error.kind, 'http')
      assert.equal(error.code, 'HTTP_404')
      assert.equal(error.retryable, false)
      assert.match(error.message, /HTTP 404/)
      return true
    }),
  )
})

test('后端 JSON 错误（success=false）：按 code 分类，文案可读', async () => {
  globalThis.fetch = async () =>
    jsonResponse({
      success: false,
      data: null,
      error: { code: 'TASK_NOT_READY', message: 'task not ready', retryable: true },
      request_id: 'rid-biz',
    })

  await assert.rejects(
    () => request('/generations/t1/result'),
    expectApiError((error) => {
      assert.equal(error.kind, 'business')
      assert.equal(error.code, 'TASK_NOT_READY')
      assert.equal(error.retryable, true)
      assert.equal(isRetryable(error), true)
      assert.equal(requestIdOf(error), 'rid-biz')
      assert.match(error.message, /任务还在处理中/)
      assert.equal(error.serverMessage, 'task not ready')
      return true
    }),
  )
})

test('不可重试的业务错误：retryable 原样透出，不擅自改成可重试', async () => {
  globalThis.fetch = async () =>
    jsonResponse({
      success: false,
      data: null,
      error: { code: 'INVALID_QUERY', message: 'empty query', retryable: false },
      request_id: 'rid-invalid',
    })

  await assert.rejects(
    () => request('/generations'),
    expectApiError((error) => {
      assert.equal(error.kind, 'business')
      assert.equal(error.retryable, false)
      assert.equal(isRetryable(error), false)
      assert.equal(requestIdOf(error), 'rid-invalid')
      return true
    }),
  )
})

test('非 JSON 响应（2xx）：报协议错误，不当成功', async () => {
  globalThis.fetch = async () => badJsonResponse()

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => {
      assert.equal(error.kind, 'protocol')
      assert.equal(error.code, 'INVALID_RESPONSE')
      assert.equal(error.retryable, true)
      return true
    }),
  )
})

test('响应缺 success 字段：报协议错误，不把残缺响应当成功', async () => {
  globalThis.fetch = async () => jsonResponse({ data: { ok: true } })

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => error.kind === 'protocol'),
  )
})

test('success=true 但 data 为 null：报空数据错误，不当成功', async () => {
  globalThis.fetch = async () =>
    jsonResponse({ success: true, data: null, error: null, request_id: 'rid-empty' })

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => {
      assert.equal(error.kind, 'empty')
      assert.equal(error.code, 'EMPTY_DATA')
      assert.equal(requestIdOf(error), 'rid-empty')
      return true
    }),
  )
})

test('网络失败：报 network，标记可重试并保留底层原因', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => {
      assert.equal(error.kind, 'network')
      assert.equal(error.code, 'NETWORK_ERROR')
      assert.equal(error.retryable, true)
      assert.equal(error.serverMessage, 'Failed to fetch')
      assert.match(error.message, /网络连接失败/)
      return true
    }),
  )
})

test('超时：主动 abort 后报 timeout，不误判为网络失败', async () => {
  globalThis.fetch = (_input, init) =>
    new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => {
        reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))
      })
    })

  await assert.rejects(
    () => request('/slow', { timeoutMs: 20 }),
    expectApiError((error) => {
      assert.equal(error.kind, 'timeout')
      assert.equal(error.code, 'TIMEOUT')
      assert.equal(error.retryable, true)
      return true
    }),
  )
})

test('调用方主动取消：报 network/ABORTED，不算超时', async () => {
  const controller = new AbortController()
  controller.abort()
  globalThis.fetch = async () => {
    throw new Error('fetch 不应被调用')
  }

  await assert.rejects(
    () => request('/x', { signal: controller.signal }),
    expectApiError((error) => {
      assert.equal(error.kind, 'network')
      assert.equal(error.code, 'ABORTED')
      assert.equal(error.retryable, false)
      return true
    }),
  )
})

test('未知错误码：保留后端 message，request_id 缺失时不伪造', async () => {
  globalThis.fetch = async () =>
    jsonResponse({
      success: false,
      data: null,
      error: { code: 'SOMETHING_NEW', message: '后端原文说明', retryable: false },
      request_id: '',
    })

  await assert.rejects(
    () => request('/x'),
    expectApiError((error) => {
      assert.equal(error.code, 'SOMETHING_NEW')
      assert.equal(error.message, '后端原文说明')
      assert.equal(requestIdOf(error), '')
      return true
    }),
  )
})
