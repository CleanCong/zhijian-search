// 页面框架：提问 → 生成任务 → 播放器 + 知识展示。
//
// 数据流：
//   POST /generations               创建任务
//   GET  /generations/{id}          轮询到终态，拿到 package_id / script_id
//   GET  /generations/{id}/result   拿 package 与 script
//   GET  /generations/{id}/trace    KnowledgePanel 自己拉
//
// 没有任务时（首次进入、或后端不可用）用演示数据，页面仍可完整浏览。
import { useCallback, useEffect, useRef, useState } from 'react'
import { APP_NAME } from './config'
import Player from './components/player/Player'
import KnowledgePanel from './components/knowledge/KnowledgePanel'
import {
  createGeneration,
  getGeneration,
  getResult,
  isTerminal,
  type GenerationResult,
} from './api/generation'
import { ApiError } from './api/client'
import type { Depth, Script } from './types/ui'
import { normalizeScriptMap } from './types/ui'

/** 轮询上限。真实模式一次约 25-30 秒，留足余量。 */
const POLL_TIMEOUT_MS = 120_000
const POLL_INTERVAL_MS = 800

type Phase = 'idle' | 'running' | 'done' | 'failed'

export default function App() {
  const [query, setQuery] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [stageLabel, setStageLabel] = useState('')
  const [taskId, setTaskId] = useState('')
  const [result, setResult] = useState<GenerationResult | null>(null)
  const [error, setError] = useState('')
  const cancelled = useRef(false)

  useEffect(
    () => () => {
      cancelled.current = true
    },
    [],
  )

  const submit = useCallback(
    async (raw: string) => {
      const q = raw.trim()
      if (!q || phase === 'running') return

      cancelled.current = false
      setPhase('running')
      setError('')
      setResult(null)
      setStageLabel('正在创建任务…')

      try {
        const task = await createGeneration({ query: q, depth: 'beginner' })
        const id = task.task_id
        setTaskId(id)

        const deadline = Date.now() + POLL_TIMEOUT_MS
        let last = task

        while (!cancelled.current) {
          if (Date.now() > deadline) throw new Error('生成超时（超过 120 秒）')
          if (isTerminal(last.status)) break

          setStageLabel(stageTextOf(last))
          await sleep(POLL_INTERVAL_MS)
          last = await getGeneration(id)
        }

        if (cancelled.current) return

        if (last.status === 'failed') {
          setPhase('failed')
          setError(
            (last.error as { message?: string } | undefined)?.message ??
              '生成失败，请重试',
          )
          return
        }

        setStageLabel('正在取结果…')
        const r = await getResult(id)
        setResult(r)
        setPhase('done')
      } catch (exc) {
        if (cancelled.current) return
        setPhase('failed')
        setError(
          exc instanceof ApiError
            ? exc.message
            : (exc as Error).message || '请求失败',
        )
      }
    },
    [phase],
  )

  // 单档脚本包装成三档 —— 后端 /result 只返回当前 depth 的脚本，
  // 切深度时走 switchDepth 重新拉。这里先用同一份，保证播放器不空。
  const scripts = result?.script ? toScriptMap(result.script) : undefined

  const title =
    scripts?.beginner.title ||
    (phase === 'idle' ? '问一个问题，看它把材料讲清楚' : query)

  return (
    <main className="app-shell">
      <header className="app-header">
        <span className="app-name">{APP_NAME}</span>
        <span className={result ? 'live-flag' : 'demo-flag'}>
          {result ? `真实任务 · ${taskId.slice(0, 10)}` : '演示数据'}
        </span>
      </header>

      <form
        className="ask-form"
        onSubmit={(e) => {
          e.preventDefault()
          void submit(query)
        }}
      >
        <input
          className="ask-input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="例如：为什么飞机那么重，却能飞起来？"
          disabled={phase === 'running'}
        />
        <button
          className="ask-button"
          type="submit"
          disabled={phase === 'running' || !query.trim()}
        >
          {phase === 'running' ? '生成中…' : '生成讲解'}
        </button>
      </form>

      {phase === 'running' && <p className="ask-status">{stageLabel}</p>}

      {phase === 'failed' && (
        <div className="ask-error">
          <strong>生成失败</strong>
          <span>{error}</span>
          <button type="button" onClick={() => void submit(query)}>
            重试
          </button>
        </div>
      )}

      {result && result.warnings.length > 0 && (
        <div className="ask-warning">
          <strong>本次结果不完整</strong>
          {result.warnings.map((w, i) => (
            <span key={i}>{w}</span>
          ))}
        </div>
      )}

      <h1 className="question">{title}</h1>

      <Player scripts={scripts} />

      <KnowledgePanel
        package={result?.package ?? undefined}
        taskId={taskId || undefined}
      />

      {result && result.notes.length > 0 && (
        <details className="ask-notes">
          <summary>过程信息（{result.notes.length}）</summary>
          <ul>
            {result.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </details>
      )}
    </main>
  )
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

/** 从任务状态里挑出「正在跑」的阶段，翻译成人话。 */
function stageTextOf(task: { progress?: number; stages?: unknown[] }): string {
  const map: Record<string, string> = {
    retrieving: '正在检索来源…',
    extracting: '正在抽取主张…',
    building_knowledge: '正在判断证据关系…',
    generating_script: '正在生成讲解脚本…',
    generating_audio: '正在合成音频…',
  }
  const running = (task.stages ?? []).find(
    (s) => (s as { status?: string }).status === 'running',
  ) as { stage?: string } | undefined

  if (running?.stage) return map[running.stage] ?? `${running.stage}…`
  return `处理中（${task.progress ?? 0}%）`
}

/**
 * 单档脚本 → 三档映射。
 *
 * 后端 /result 只返回当前 depth 的脚本，但播放器的类型要求三档都有。
 * 三档先指向同一份，切换深度时由 switchDepth 重新取真实脚本覆盖。
 */
function toScriptMap(raw: unknown): Record<Depth, Script> {
  return normalizeScriptMap({
    beginner: raw,
    advanced: raw,
    professional: raw,
  })
}
