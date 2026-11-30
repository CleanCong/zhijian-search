// 由 C 维护的 API 客户端约定，B 不要修改协议相关部分。
const BASE = '/api/v1'

export interface ApiResponse<T> {
  success: boolean
  data: T | null
  error: { code: string; message: string; retryable: boolean } | null
  request_id: string
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  const body: ApiResponse<T> = await res.json()

  if (!body.success) {
    // 按 code 分支，不要解析 message 文本
    throw Object.assign(new Error(body.error?.message ?? '请求失败'), {
      code: body.error?.code,
      retryable: body.error?.retryable,
      requestId: body.request_id,
    })
  }
  return body.data as T
}
