import { request } from './client'
import type { components } from '../types/api'
import type { TraceBudget } from '../types/trace'
import { normalizeBudget } from '../types/trace'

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

/**
 * B-Q1：读执行轨迹里的预算快照。
 * trace 响应在 OpenAPI 中是 unknown，因此 data 用 Record 接收再归一化出 budget。
 * 失败不在这里吞掉，由调用方决定如何降级（页面仍按「分析完成」正常展示）。
 */
export async function getTraceBudget(taskId: string): Promise<TraceBudget> {
  const data = await request<Record<string, unknown>>(
    `/generations/${encodeURIComponent(taskId)}/trace`,
  )
  return normalizeBudget(data?.budget)
}
