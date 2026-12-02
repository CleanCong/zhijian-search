// 由 C 维护的 API 客户端约定，B 不要修改协议相关部分。
// BASE / ApiResponse<T> / request(path, init) 的形状保持不变；
// B2-4 只在外层补错误分类、超时、request_id 追踪，不改协议。
const BASE = '/api/v1'

/** 默认超时：长任务用轮询避开，单次请求不应无限挂着。 */
export const DEFAULT_TIMEOUT_MS = 15_000

export interface ApiResponse<T> {
  success: boolean
  data: T | null
  error: { code: string; message: string; retryable: boolean } | null
  request_id: string
}

/** 在 RequestInit 上可选覆盖超时时间，其余字段原样交给 fetch。 */
export interface RequestOptions extends RequestInit {
  timeoutMs?: number
}

export type ApiErrorKind =
  | 'http'        // HTTP 非 2xx
  | 'business'    // 200 + success=false
  | 'protocol'    // 非 JSON / 响应格式不对
  | 'network'     // 网络失败 / 请求取消
  | 'timeout'     // 主动超时
  | 'empty'       // success=true 但 data 为空

/**
 * 统一错误对象。kind 用来分类，code 保留后端错误码，
 * retryable 决定 UI 是否显示重试按钮，requestId 用于追踪。
 */
export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly code: string
  readonly retryable: boolean
  readonly requestId?: string
  readonly status?: number
  /** 后端原文，排障用；界面显示 message（已做中文化）。 */
  readonly serverMessage?: string

  constructor(
    kind: ApiErrorKind,
    message: string,
    options: {
      code: string
      retryable: boolean
      requestId?: string
      status?: number
      serverMessage?: string
    },
  ) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.code = options.code
    this.retryable = options.retryable
    this.requestId = options.requestId
    this.status = options.status
    this.serverMessage = options.serverMessage
  }
}

/** 后端错误码 → 用户能看懂的话；未命中的码保留后端 message。 */
const FRIENDLY_MESSAGES: Record<string, string> = {
  INVALID_QUERY: '问题不能为空。',
  INVALID_DEPTH: '讲解深度不合法。',
  VALIDATION_ERROR: '提交内容有误，请检查后重试。',
  NOT_FOUND: '请求的资源不存在。',
  METHOD_NOT_ALLOWED: '请求方式不被支持。',
  TASK_NOT_FOUND: '任务不存在或已过期。',
  TASK_NOT_READY: '任务还在处理中，请稍后再试。',
  TASK_CANCELLED: '任务已取消。',
  TASK_TIMEOUT: '任务处理超时，请重试。',
  GENERATION_FAILED: '内容生成失败，请重试。',
  LLM_FAILED: '模型服务暂时不可用，请重试。',
  RETRIEVAL_FAILED: '检索服务暂时不可用，请重试。',
  QUOTA_EXCEEDED: '本轮额度已用完。',
  INTERNAL_ERROR: '服务暂时不可用，请稍后重试。',
  HTTP_ERROR: '请求未能完成，请稍后重试。',
  INVALID_RESPONSE: '服务返回了无法解析的响应，请稍后重试。',
  EMPTY_DATA: '服务没有返回数据，请重试。',
  TIMEOUT: '请求超时，请检查网络后重试。',
  NETWORK_ERROR: '网络连接失败，请检查网络后重试。',
  ABORTED: '请求已取消。',
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

interface ResponseInfo {
  success?: boolean
  data?: unknown
  requestId?: string
  code?: string
  message?: string
  retryable?: boolean
}

function readResponseInfo(body: unknown): ResponseInfo {
  const root = isRecord(body) ? body : {}
  const err = isRecord(root.error) ? root.error : {}
  return {
    success: typeof root.success === 'boolean' ? root.success : undefined,
    data: root.data,
    requestId: typeof root.request_id === 'string' ? root.request_id : undefined,
    code: typeof err.code === 'string' ? err.code : undefined,
    message: typeof err.message === 'string' ? err.message : undefined,
    retryable: typeof err.retryable === 'boolean' ? err.retryable : undefined,
  }
}

function friendlyMessage(code: string | undefined, serverMessage: string | undefined, fallback: string): string {
  if (code && FRIENDLY_MESSAGES[code]) return FRIENDLY_MESSAGES[code]
  return serverMessage || fallback
}

/** UI 用它决定是否显示重试按钮。 */
export function isRetryable(error: unknown): boolean {
  return error instanceof ApiError && error.retryable
}

/** UI / 日志用它带出 request_id；没有则 undefined，不伪造。 */
export function requestIdOf(error: unknown): string | undefined {
  return error instanceof ApiError ? error.requestId : undefined
}

export async function request<T>(path: string, init: RequestOptions = {}): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal, ...fetchInit } = init
  const controller = new AbortController()
  let timedOut = false
  let callerAborted = false

  const onCallerAbort = () => {
    callerAborted = true
    controller.abort()
  }
  if (signal) {
    if (signal.aborted) onCallerAbort()
    else signal.addEventListener('abort', onCallerAbort, { once: true })
  }

  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  try {
    if (controller.signal.aborted) {
      throw new ApiError('network', FRIENDLY_MESSAGES.ABORTED, {
        code: 'ABORTED',
        retryable: false,
      })
    }

    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...fetchInit,
      signal: controller.signal,
    })

    // 非 2xx 一律失败，不因为响应体恰好长得像 success=true 就当成功。
    if (!res.ok) {
      let raw: unknown = null
      try {
        raw = await res.json()
      } catch {
        // 代理 / 网关可能返回 HTML，取不到结构化错误也照常报错。
      }
      const info = readResponseInfo(raw)
      const code = info.code ?? `HTTP_${res.status}`
      throw new ApiError(
        'http',
        friendlyMessage(code, info.message, `请求失败（HTTP ${res.status}）`),
        {
          code,
          retryable: info.retryable ?? (res.status >= 500 || res.status === 429),
          requestId: info.requestId,
          status: res.status,
          serverMessage: info.message,
        },
      )
    }

    let body: unknown
    try {
      body = await res.json()
    } catch {
      throw new ApiError('protocol', FRIENDLY_MESSAGES.INVALID_RESPONSE, {
        code: 'INVALID_RESPONSE',
        retryable: true,
      })
    }

    const info = readResponseInfo(body)
    if (info.success !== true && info.success !== false) {
      throw new ApiError('protocol', FRIENDLY_MESSAGES.INVALID_RESPONSE, {
        code: 'INVALID_RESPONSE',
        retryable: true,
        requestId: info.requestId,
      })
    }

    // 按 code 分支，不解析 message 文本；这里只是保留原约定的错误形状。
    if (info.success === false) {
      const code = info.code ?? 'UNKNOWN_ERROR'
      throw new ApiError(
        'business',
        friendlyMessage(code, info.message, '请求失败，请稍后重试。'),
        {
          code,
          retryable: info.retryable ?? false,
          requestId: info.requestId,
          serverMessage: info.message,
        },
      )
    }

    if (info.data === null || info.data === undefined) {
      throw new ApiError('empty', FRIENDLY_MESSAGES.EMPTY_DATA, {
        code: 'EMPTY_DATA',
        retryable: true,
        requestId: info.requestId,
      })
    }

    return info.data as T
  } catch (error) {
    if (error instanceof ApiError) throw error

    if (timedOut) {
      throw new ApiError('timeout', FRIENDLY_MESSAGES.TIMEOUT, {
        code: 'TIMEOUT',
        retryable: true,
      })
    }
    if (callerAborted || (isRecord(error) && error.name === 'AbortError')) {
      throw new ApiError('network', FRIENDLY_MESSAGES.ABORTED, {
        code: 'ABORTED',
        retryable: false,
      })
    }

    const detail = error instanceof Error ? error.message : String(error)
    throw new ApiError('network', FRIENDLY_MESSAGES.NETWORK_ERROR, {
      code: 'NETWORK_ERROR',
      retryable: true,
      serverMessage: detail,
    })
  } finally {
    clearTimeout(timer)
    if (signal) signal.removeEventListener('abort', onCallerAbort)
  }
}
