import { request } from './client'
import type { components } from '../types/api'

type CreateGenerationRequest = components['schemas']['CreateGenerationRequest']
type SwitchDepthRequest = components['schemas']['SwitchDepthRequest']

export interface GenerationTask {
  task_id: string
  status: string
  progress: number
  message?: string
}

export interface GenerationResult {
  task_id: string
  package_id: string | null
  script_id: string | null
  depth: string
  status: string
  warnings: string[]
  package: unknown
  script: unknown
  trace: unknown[]
}

/** 创建生成任务，立即返回 task_id（不等生成完成）。 */
export function createGeneration(payload: CreateGenerationRequest) {
  return request<GenerationTask>('/generations', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/** 查询任务状态，前端据此显示进度。 */
export function getGeneration(taskId: string) {
  return request<GenerationTask>(`/generations/${encodeURIComponent(taskId)}`)
}

/** 拿到结果：包含 package 与 script。 */
export function getResult(taskId: string) {
  return request<GenerationResult>(`/generations/${encodeURIComponent(taskId)}/result`)
}

/** 切换深度：只重生成脚本，复用知识包。 */
export function switchDepth(taskId: string, payload: SwitchDepthRequest) {
  return request<{ script_id: string; package_id: string }>(
    `/generations/${encodeURIComponent(taskId)}/script`,
    { method: 'POST', body: JSON.stringify(payload) },
  )
}
