import { request } from './client'

/**
 * 追问接口。后端 health.features.dialogue 当前为 false（阶段 4 才有），
 * 所以这里先定义好调用形状，但界面不主动调用。
 */
export function askQuestion(packageId: string, question: string) {
  return request<{ answer: string }>(
    `/packages/${encodeURIComponent(packageId)}/questions`,
    { method: 'POST', body: JSON.stringify({ question }) },
  )
}
