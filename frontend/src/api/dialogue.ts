import { ApiError, request } from './client'
import { isGrounding, type Grounding } from '../components/knowledge/grounding'

/**
 * 追问接口：POST /api/v1/packages/{package_id}/questions
 * 契约由 M3 冻结，答案与 grounding 都由后端 C 生成/判定；这里只做解析与传输。
 *
 * 注意：src/types/api.ts 是生成物，当前尚未包含新的 AskData 强类型，
 * 所以在 API 层定义与冻结契约一致的形状，不手改生成物。
 */
export interface AskAnswer {
  answer: string
  grounding: Grounding
  evidence_ids: string[]
  claim_ids: string[]
  /** 后端过渡字段：为 true 时是占位响应，UI 不当成真实答案展示。 */
  placeholder?: boolean
}

function protocolError(): ApiError {
  return new ApiError('protocol', '追问服务返回了无法解析的答案，请稍后重试。', {
    code: 'INVALID_RESPONSE',
    retryable: true,
  })
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : []
}

/**
 * 把后端数据收窄成展示层能安全渲染的形状。
 * - answer 不是字符串（旧占位曾返回 dict）→ 报协议错误，绝不渲染成 [object Object]；
 * - grounding 非法或缺失 → 降级 unknown（保守，不默认成「有依据」）；
 * - ID 列表不是数组 → 空列表，不伪造来源。
 */
export function parseAskAnswer(raw: unknown): AskAnswer {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw protocolError()
  const data = raw as Record<string, unknown>
  if (typeof data.answer !== 'string' || data.answer.trim() === '') throw protocolError()

  const grounding: Grounding =
    typeof data.grounding === 'string' && isGrounding(data.grounding)
      ? data.grounding
      : 'unknown'

  return {
    answer: data.answer,
    grounding,
    evidence_ids: stringList(data.evidence_ids),
    claim_ids: stringList(data.claim_ids),
    placeholder: data.placeholder === true,
  }
}

export function askQuestion(packageId: string, question: string): Promise<AskAnswer> {
  return request<unknown>(`/packages/${encodeURIComponent(packageId)}/questions`, {
    method: 'POST',
    body: JSON.stringify({ question }),
  }).then(parseAskAnswer)
}
