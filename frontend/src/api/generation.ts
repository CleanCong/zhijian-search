import { request } from './client'
import type { components } from '../types/api'
import type { ApiKnowledgePackage } from '../types/package'
import type { ApiScript } from '../types/ui'
import type { TraceBudget } from '../types/trace'
import { normalizeBudget } from '../types/trace'

type CreateGenerationRequest = components['schemas']['CreateGenerationRequest']
type SwitchDepthRequest = components['schemas']['SwitchDepthRequest']
type TaskStatusData = components['schemas']['GenerationTaskData']

/**
 * 任务状态。基于 OpenAPI 生成的类型 ——
 * 手写版漏了 notes 字段，后端加了没人知道。
 */
export type GenerationTask = TaskStatusData & {
  task_id: string
  status: string
}

/**
 * 生成结果。
 *
 * package / script 从 unknown 改成具体类型：
 * 之前是 unknown，前端拿不到字段提示只能靠 any 强转，
 * 后端改字段 tsc 也不会发现。
 */
export interface GenerationResult {
  task_id: string
  package_id: string | null
  script_id: string | null
  depth: string
  status: string
  /** 影响任务状态的降级原因。有内容时 status 一定是 partial_failed */
  warnings: string[]
  /** 不影响状态的过程信息（检索摘要、planner 降级、知识质量提示） */
  notes: string[]
  package: ApiKnowledgePackage | null
  script: ApiScript | null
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
  return request<GenerationResult>(
    `/generations/${encodeURIComponent(taskId)}/result`,
  )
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
 * 失败不在这里吞掉，由调用方决定如何降级。
 */
export async function getTraceBudget(taskId: string): Promise<TraceBudget> {
  const data = await request<Record<string, unknown>>(
    `/generations/${encodeURIComponent(taskId)}/trace`,
  )
  return normalizeBudget(data?.budget)
}

/** 任务是否已结束（成功 / 部分成功 / 失败）。 */
export function isTerminal(status: string): boolean {
  return (
    status === 'completed' ||
    status === 'partial_failed' ||
    status === 'failed'
  )
}
