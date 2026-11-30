// Mock 阶段的前端展示类型。
// 第 6 步接入真实后端后，这里应改为 extends src/types/api.ts 的生成类型，
// 不要手写重复字段，也不要手工编辑生成物。

export type Depth = 'beginner' | 'advanced' | 'professional'

export interface SceneVisual {
  type: string
  description: string
  asset_url: string | null
  data: unknown
  left: unknown
  right: unknown
}

export interface Scene {
  scene_id: string
  order: number
  start_ms: number
  end_ms: number
  narration: string
  subtitle: string
  visual: SceneVisual
  highlight_terms: string[]
  claim_ids: string[]
  evidence_ids: string[]
  audio_url: string | null
  audio_duration_ms: number
}

export interface Script {
  schema_version: string
  script_id: string
  package_id: string
  depth: Depth
  title: string
  scenes: Scene[]
  total_duration_ms: number
  meta: Record<string, unknown>
}
