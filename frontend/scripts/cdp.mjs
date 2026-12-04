// 零依赖 CDP 客户端：用 Node 22 原生 WebSocket 驱动系统 Edge。
// 仅用于 M2 播放器真实验收（1a/1d/1e/1f），不进入应用运行时。
// 不下载 playwright / chromium，复用本机已安装的 Edge。

export class CDP {
  constructor(ws) {
    this.ws = ws
    this.nextId = 1
    this.pending = new Map()
    this.events = new Map()
    ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data)
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id)
        this.pending.delete(msg.id)
        if (msg.error) reject(new Error(`CDP ${msg.id}: ${msg.error.message}`))
        else resolve(msg.result)
      } else if (msg.method && this.events.has(msg.method)) {
        for (const fn of this.events.get(msg.method)) fn(msg.params)
      }
    })
  }

  static async connect(wsUrl) {
    const ws = new WebSocket(wsUrl)
    await new Promise((resolve, reject) => {
      ws.addEventListener('open', resolve, { once: true })
      ws.addEventListener('error', (e) => reject(e.error || new Error('ws error')), { once: true })
    })
    return new CDP(ws)
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++
    const payload = { id, method, params }
    if (sessionId) payload.sessionId = sessionId
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.ws.send(JSON.stringify(payload))
    })
  }

  on(method, fn) {
    if (!this.events.has(method)) this.events.set(method, [])
    this.events.get(method).push(fn)
  }

  close() {
    this.ws.close()
  }
}

/** 新建目标页并附着，返回 { cdp, sessionId, targetId }。 */
export async function newPage(cdp, url) {
  const { targetId } = await cdp.send('Target.createTarget', { url })
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true })
  await cdp.send('Page.enable', {}, sessionId)
  await cdp.send('Runtime.enable', {}, sessionId)
  return { sessionId, targetId }
}

/** 在页面里求值并取回 JSON 可序列化结果。 */
export async function evaluate(cdp, sessionId, expression) {
  const r = await cdp.send(
    'Runtime.evaluate',
    { expression, returnByValue: true, awaitPromise: true },
    sessionId,
  )
  if (r.exceptionDetails) {
    throw new Error(`evaluate: ${r.exceptionDetails.text} ${r.exceptionDetails.exception?.description || ''}`)
  }
  return r.result.value
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

/** 等待页面 DOM content loaded（轮询 document.readyState）。 */
export async function waitReady(cdp, sessionId, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    const state = await evaluate(cdp, sessionId, 'document.readyState')
    if (state === 'complete' || state === 'interactive') return state
    await sleep(200)
  }
  throw new Error('waitReady timeout')
}
