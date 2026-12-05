/**
 * 阶段六 B-1 · 前端行为埋点。
 *
 * 边界（与 C 的 /api/v1/events 契约一致）：
 * - 六类事件白名单，不用已废弃的 followup_asked；
 * - 匿名 session_id 只在内存生成，不写 localStorage、不采集 IP、不建账号；
 * - 单批 ≤ 20 条，props 序列化 ≤ 2KB，反馈正文截断 500 字；
 * - 上报失败静默吞掉，绝不阻塞提问 / 播放 / 追问；
 * - 不接第三方分析平台，不在接口之外另存一份事件。
 */

export const EVENT_NAMES = [
  'question_submitted',
  'explanation_opened',
  'source_viewed',
  'controversy_expanded',
  'followup_submitted',
  'feedback_submitted',
] as const

export type EventName = (typeof EVENT_NAMES)[number]
export type EventProps = Record<string, string | number | boolean | null | undefined>

export interface EventInput {
  event: EventName
  props?: EventProps
}

export interface EventRecord {
  event: EventName
  session_id: string
  task_id: string
  package_id: string
  ts: string
  props: Record<string, string | number | boolean>
}

export const MAX_BATCH = 20
export const MAX_PROPS_BYTES = 2048
export const MAX_TEXT_LEN = 500
const FLUSH_DELAY_MS = 1200
const ENDPOINT = '/api/v1/events'

let sessionId = makeSessionId()
let context: { task_id: string; package_id: string } = { task_id: '', package_id: '' }
let queue: EventRecord[] = []
let timer: ReturnType<typeof setTimeout> | null = null

/** 匿名会话串：进程内生成，刷新即换，不含任何可识别信息。 */
export function makeSessionId(): string {
  const c = globalThis.crypto as Crypto | undefined
  if (c && typeof c.randomUUID === 'function') return `s-${c.randomUUID().slice(0, 12)}`
  return `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

/** 过滤空值、截断长文本，保证 props 可序列化且体积可控。 */
export function sanitizeProps(props: EventProps = {}): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = {}
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null) continue
    if (typeof value === 'string') out[key] = value.slice(0, MAX_TEXT_LEN)
    else out[key] = value
  }
  // UTF-8 粗估：中文按 3 字节算，逐字段丢到限额内（保留先写入的重要字段）。
  let bytes = 0
  for (const [key, value] of Object.entries(out)) {
    const size = new TextEncoder().encode(`${key}=${String(value)}`).length
    if (bytes + size > MAX_PROPS_BYTES) delete out[key]
    else bytes += size
  }
  return out
}

/** 构造一条合法记录；非法事件名返回 null，绝不上报。 */
export function toRecord(input: EventInput, at = Date.now()): EventRecord | null {
  if (!EVENT_NAMES.includes(input.event)) return null
  return {
    event: input.event,
    session_id: sessionId,
    task_id: context.task_id,
    package_id: context.package_id,
    ts: String(at),
    props: sanitizeProps(input.props),
  }
}

/** 单批上限 20；超出的分批返回，避免整批被后端拒绝。 */
export function chunk(records: EventRecord[], size = MAX_BATCH): EventRecord[][] {
  const batches: EventRecord[][] = []
  for (let i = 0; i < records.length; i += size) batches.push(records.slice(i, i + size))
  return batches
}

/** 任务/包上下文由 App 在拿到结果后写入，事件带上但不做用户标识。 */
export function setEventContext(next: { task_id?: string; package_id?: string }): void {
  if (typeof next.task_id === 'string') context.task_id = next.task_id
  if (typeof next.package_id === 'string') context.package_id = next.package_id
}

/** 重置会话（仅供测试与自测脚本使用）。 */
export function resetAnalytics(): void {
  sessionId = makeSessionId()
  context = { task_id: '', package_id: '' }
  queue = []
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

function scheduleFlush(): void {
  if (timer !== null) return
  timer = setTimeout(() => {
    timer = null
    void flush()
  }, FLUSH_DELAY_MS)
}

/** 入队一个事件；失败与非法输入都静默返回。 */
export function track(event: EventName, props: EventProps = {}): void {
  const record = toRecord({ event, props })
  if (!record) return
  queue.push(record)
  if (queue.length >= MAX_BATCH) void flush()
  else scheduleFlush()
}

/** 立即上报队列；吞掉一切异常，不阻塞主流程。 */
export async function flush(): Promise<void> {
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
  if (queue.length === 0) return
  const pending = queue
  queue = []
  try {
    for (const batch of chunk(pending)) {
      await fetch(ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ events: batch }),
        keepalive: true,
      }).catch(() => undefined)
    }
  } catch {
    // 埋点失败不影响任何用户操作。
  }
}

/** URL 粗分来源类型，只用于统计，不做二级分类。 */
export function sourceTypeOf(url?: string | null): string {
  if (!url) return 'other'
  try {
    const host = new URL(url).hostname
    if (host.includes('zhihu')) return 'zhihu'
    if (host.includes('sohu')) return 'sohu'
    return 'other'
  } catch {
    return 'other'
  }
}
