/**
 * 阶段六 B-1/B-3：六类埋点端到端自测。
 *
 * 双通道验证，区分「前端没发」与「后端没收」：
 *  1) CDP Network 监听 POST /api/v1/events 请求体 → 六类事件是否都正确发出；
 *  2) GET /events/summary 的 recent → 用本次 session_id 过滤，看实际入库。
 * 公网偶发 ECONNRESET 会落在 flush() 的静默 catch 里，此时 Network 可见但 summary 不可见，
 * 单独列为「上报链路抖动」，不算前端埋点缺陷。
 *
 * 运行：
 *   VITE_API_TARGET=http://47.238.165.6:8000 npm run dev -- --port 5175
 *   node scripts/verify-events.mjs http://127.0.0.1:5175/?task_id=task_306b114b
 */
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const APP_URL = process.argv[2] || 'http://127.0.0.1:5175/?task_id=task_306b114b'
const SUMMARY = 'http://47.238.165.6:8000/api/v1/events/summary?days=1'
const EVENTS = [
  'question_submitted',
  'explanation_opened',
  'source_viewed',
  'controversy_expanded',
  'followup_submitted',
  'feedback_submitted',
]

const version = await (await fetch('http://127.0.0.1:9222/json/version')).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await cdp.send('Network.enable', {}, sessionId)

// 收集本次页面发出的 /events 请求体
const sent = []
cdp.on('Network.requestWillBeSent', (p) => {
  if (!p.request.url.includes('/api/v1/events') || p.request.method !== 'POST') return
  try {
    const body = JSON.parse(p.request.postData || '{}')
    for (const e of body.events || []) sent.push(e)
  } catch { /* 忽略非 JSON 请求 */ }
})
const failures = []
cdp.on('Network.loadingFailed', (p) => {
  if (p.errorText) failures.push(p.errorText)
})

await waitReady(cdp, sessionId)
await sleep(3500)

const run = (expr) => evaluate(cdp, sessionId, expr)

/** 滚动到元素并用真实鼠标点击（audio.play 需要用户手势）。 */
async function clickAt(selector, textMatch = '') {
  const box = await run(`(() => {
    const nodes = [...document.querySelectorAll(${JSON.stringify(selector)})]
    const el = ${textMatch ? `nodes.find(n => n.textContent.includes(${JSON.stringify(textMatch)}))` : 'nodes[0]'}
    if (!el) return null
    el.scrollIntoView({ block: 'center' })
    const r = el.getBoundingClientRect()
    return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2), label: el.textContent.trim().slice(0, 30) }
  })()`)
  if (!box) throw new Error(`未找到可点击元素: ${selector} ${textMatch}`)
  for (const type of ['mousePressed', 'mouseReleased']) {
    await cdp.send('Input.dispatchMouseEvent', {
      type, x: box.x, y: box.y, button: 'left', clickCount: 1,
    }, sessionId)
  }
  await sleep(1600) // 埋点缓冲 1.2s 后自动 flush
  return box.label
}

function setValue(selector, text, tag) {
  return run(`(() => {
    const input = document.querySelector(${JSON.stringify(selector)})
    if (!input) return null
    const setter = Object.getOwnPropertyDescriptor(${tag}.prototype, 'value').set
    setter.call(input, ${JSON.stringify(text)})
    input.dispatchEvent(new Event('input', { bubbles: true }))
    return input.value
  })()`)
}

console.log('触发 explanation_opened …', await clickAt('.play-button'))
await clickAt('.play-button') // 暂停，避免播完切帧干扰
console.log('触发 source_viewed …', await clickAt('.source-toggle', '查看来源'))
console.log('触发 controversy_expanded …', await clickAt('.viewpoint-toggle'))
await setValue('.question-form input', '月亮为什么跟着人走', 'HTMLInputElement')
await sleep(200)
console.log('触发 followup_submitted …', await clickAt('.question-form button'))
await run(`(() => { const d = document.querySelector('.feedback-block'); if (d) d.open = true; return !!d })()`)
await setValue('.feedback-block textarea', '自测：解释比较清楚，但希望多给一条来源。', 'HTMLTextAreaElement')
await sleep(200)
console.log('触发 feedback_submitted …', await clickAt('.feedback-submit'))
await setValue('.ask-input', '猫为什么喜欢钻纸箱', 'HTMLInputElement')
await sleep(200)
console.log('触发 question_submitted …', await clickAt('.ask-button'))
await sleep(2500)

// 通道 1：Network 请求体
const sentNames = [...new Set(sent.map((e) => e.event))]
console.log(`\n[Network] 共发出 ${sent.length} 条事件：`, JSON.stringify(sentNames))
const frontPass = EVENTS.filter((e) => sentNames.includes(e))
const frontFail = EVENTS.filter((e) => !sentNames.includes(e))
for (const e of EVENTS) console.log(`${sentNames.includes(e) ? 'PASS' : 'FAIL'}  前端发出  ${e}`)

// 通道 2：summary（带重试）
let summary = null
for (let i = 0; i < 4 && !summary; i++) {
  try {
    const r = await fetch(SUMMARY)
    if (r.ok) summary = (await r.json())?.data || {}
  } catch { await sleep(1200) }
}
const sessionIds = [...new Set(sent.map((e) => e.session_id))]
const landed = summary?.recent?.filter((e) => sessionIds.includes(e.session_id)) || []
const landedNames = [...new Set(landed.map((e) => e.event))]
console.log(`\n[Summary] 本次 session 入库 ${landed.length} 条：`, JSON.stringify(landedNames))
console.log(`[Summary] by_event：`, JSON.stringify(summary?.by_event || {}))
if (failures.length) console.log(`[Network] 失败请求错误：`, JSON.stringify([...new Set(failures)].slice(0, 5)))

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const ok = frontFail.length === 0
console.log(`\n前端六类事件：${frontPass.length}/${EVENTS.length}` + (frontFail.length ? `；缺失: ${frontFail.join(', ')}` : ' 全部发出'))
console.log(`入库六类事件：${landedNames.length}/${EVENTS.length}` + (landedNames.length < EVENTS.length ? '（公网 /events 上报抖动，见失败请求）' : ''))
process.exit(ok ? 0 : 1)
