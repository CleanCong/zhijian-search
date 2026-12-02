// 播放器展示类型：从 OpenAPI 生成类型派生（src/types/api.ts 自动生成，勿手改）。
// 这里只显式收窄组件需要的字段，并给出归一化函数，不用 as any / as unknown as。

import type { components } from './api'
import {
  DEPTHS,
  isRecord,
  list,
  num,
  oneOf,
  strings,
  text,
} from './package'

export type ApiScript = components['schemas']['Script']
type ApiScene = components['schemas']['Scene']
type ApiVisual = components['schemas']['Visual']

export type Depth = NonNullable<ApiScript['depth']>
export type VisualType = NonNullable<ApiVisual['type']>
export type Visual = ApiVisual

export type Scene = Omit<
  ApiScene,
  'visual' | 'highlight_terms' | 'claim_ids' | 'evidence_ids' | 'audio_url' | 'audio_duration_ms'
> & {
  visual: Visual
  highlight_terms: string[]
  claim_ids: string[]
  evidence_ids: string[]
  audio_url: string | null
  audio_duration_ms: number | null
}

export type Script = Omit<ApiScript, 'scenes' | 'meta'> & {
  scenes: Scene[]
  meta: Record<string, unknown>
}

const VISUAL_TYPES = ['illustration', 'text', 'diagram', 'chart', 'formula', 'comparison'] as const

function normalizeVisual(raw: Record<string, unknown>): Visual {
  return {
    type: oneOf(raw.type, VISUAL_TYPES, 'text'),
    description: text(raw.description),
    asset_url: typeof raw.asset_url === 'string' ? raw.asset_url : null,
    data: isRecord(raw.data) ? raw.data : null,
    left: typeof raw.left === 'string' ? raw.left : null,
    right: typeof raw.right === 'string' ? raw.right : null,
  }
}

function normalizeScene(raw: Record<string, unknown>): Scene {
  return {
    scene_id: text(raw.scene_id),
    order: num(raw.order),
    start_ms: num(raw.start_ms),
    end_ms: num(raw.end_ms),
    narration: text(raw.narration),
    subtitle: text(raw.subtitle),
    visual: normalizeVisual(isRecord(raw.visual) ? raw.visual : {}),
    highlight_terms: strings(raw.highlight_terms),
    claim_ids: strings(raw.claim_ids),
    evidence_ids: strings(raw.evidence_ids),
    audio_url: typeof raw.audio_url === 'string' ? raw.audio_url : null,
    audio_duration_ms: typeof raw.audio_duration_ms === 'number' ? raw.audio_duration_ms : null,
  }
}

function normalizeScript(raw: unknown): Script {
  const r = isRecord(raw) ? raw : {}
  return {
    schema_version: text(r.schema_version),
    script_id: text(r.script_id),
    package_id: text(r.package_id),
    depth: oneOf(r.depth, DEPTHS, 'beginner'),
    title: text(r.title),
    scenes: list(r.scenes, normalizeScene),
    total_duration_ms: num(r.total_duration_ms),
    meta: isRecord(r.meta) ? r.meta : {},
  }
}

/** 三档脚本一次归一化；后续接真实后端时同样走这个入口。 */
export function normalizeScriptMap(raw: unknown): Record<Depth, Script> {
  const r = isRecord(raw) ? raw : {}
  return {
    beginner: normalizeScript(r.beginner),
    advanced: normalizeScript(r.advanced),
    professional: normalizeScript(r.professional),
  }
}
