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
import { setEventContext, track } from './analytics/events'
import { readTaskIdFromSearch, writeTaskIdToUrl } from './taskUrl'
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
  // 区分失败来源：恢复失败重试=重新拉结果；生成失败重试=重新提交。
  const [failedKind, setFailedKind] = useState<'generate' | 'restore' | ''>('')
  const cancelled = useRef(false)

  // StrictMode 开发模式会「挂载→清理→再挂载」，清理时把 cancelled 置 true，
  // 若挂载时不重置，第二次挂载的恢复任务会被误判为已取消而卡在 loading。
  // 生产构建不双重挂载，此重置无副作用。
  useEffect(() => {
    cancelled.current = false
    return () => {
      cancelled.current = true
    }
  }, [])

  /** 取结果并填回；提交与刷新恢复共用。播放器天然从第 0 帧开始。 */
  const loadResult = useCallback(async (id: string) => {
    setStageLabel('正在取结果…')
    const r = await getResult(id)
    if (cancelled.current) return
    // 埋点上下文：后续来源/争议/追问/反馈事件都带上真实 task 与包 ID。
    setEventContext({
      task_id: id,
      package_id: (r.package as { package_id?: string } | undefined)?.package_id ?? '',
    })
    setResult(r)
    setPhase('done')
  }, [])

  // B-M2-1b：刷新后从 URL 恢复任务。任务通常已完成，直接取结果，不重新轮询。
  useEffect(() => {
    const id = readTaskIdFromSearch(window.location.search)
    if (!id) return
    setTaskId(id)
    setPhase('running')
    setStageLabel('正在恢复任务…')
    loadResult(id).catch((exc: unknown) => {
      if (cancelled.current) return
      setPhase('failed')
      setFailedKind('restore')
      setError(
        exc instanceof ApiError ? exc.message : (exc as Error).message || '恢复任务失败',
      )
    })
  }, [loadResult])

  const submit = useCallback(
    async (raw: string) => {
      const q = raw.trim()
      if (!q || phase === 'running') return

      // 校验通过才埋点：空串 / 生成中不记，避免把误触算成真实提问。
      track('question_submitted', { depth: 'beginner', query_len: q.length })
      cancelled.current = false
      setPhase('running')
      setError('')
      setFailedKind('')
      setResult(null)
      setStageLabel('正在创建任务…')

      try {
        const task = await createGeneration({ query: q, depth: 'beginner' })
        const id = task.task_id
        setTaskId(id)
        // B-M2-1b：写进 URL，刷新可恢复。replaceState 不污染历史。
        writeTaskIdToUrl(id, window.location.search)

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
          setFailedKind('generate')
          setError(
            (last.error as { message?: string } | undefined)?.message ??
              '生成失败，请重试',
          )
          return
        }

        await loadResult(id)
      } catch (exc) {
        if (cancelled.current) return
        setPhase('failed')
        setFailedKind('generate')
        setError(
          exc instanceof ApiError
            ? exc.message
            : (exc as Error).message || '请求失败',
        )
      }
    },
    [phase, loadResult],
  )

  /**
   * 失败重试：恢复失败 → 重新拉同一任务结果；生成失败 → 重新提交。
   * 不用「URL 有无 task_id」判断（创建成功后 URL 里就有 id 了），用失败来源标记区分。
   */
  const retryFailed = useCallback(async () => {
    if (failedKind === 'restore') {
      const id = readTaskIdFromSearch(window.location.search)
      if (id) {
        cancelled.current = false
        setPhase('running')
        setError('')
        await loadResult(id).catch((exc: unknown) => {
          setPhase('failed')
          setError(exc instanceof ApiError ? exc.message : (exc as Error).message || '恢复任务失败')
        })
        return
      }
    }
    await submit(query)
  }, [failedKind, loadResult, submit, query])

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
          <strong>{failedKind === 'restore' ? '任务不可用' : '生成失败'}</strong>
          <span>{error}</span>
          <button type="button" onClick={() => void retryFailed()}>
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
