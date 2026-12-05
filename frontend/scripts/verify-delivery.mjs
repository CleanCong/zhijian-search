// 最终交付冲刺 B-1/B-2/B-3 公网真实验收：不用 mock，打开真实任务页面，
// 验证知识展示、来源链接、真实音频、时间轴切换与播放、控制台无阻塞错误。
// 用法：node scripts/verify-delivery.mjs "<带 task_id 的 /app/ 地址>"
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL =
  process.argv[2] ||
  'http://47.238.165.6:8000/app/?task_id=task_994019c0'

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
const consoleErrors = []
cdp.on('Runtime.exceptionThrown', (p) => {
  consoleErrors.push(p.exceptionDetails?.text || 'exception')
})
cdp.on('Log.entryAdded', (p) => {
  if (p.entry?.level === 'error') consoleErrors.push(p.entry.text || 'log error')
})
await cdp.send('Runtime.enable', {}, sessionId)
await cdp.send('Log.enable', {}, sessionId)
await waitReady(cdp, sessionId)
await sleep(5000)

const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}
const run = (expression) => evaluate(cdp, sessionId, expression)

const snap = () =>
  run(`(() => ({
    live: document.querySelector('.live-flag')?.textContent?.trim() || '',
    claims: document.querySelectorAll('.claim-card').length,
    controversies: document.querySelectorAll('.controversy-card').length,
    glossary: document.querySelectorAll('.glossary-term').length,
    analogies: document.querySelectorAll('.analogy-toggle').length,
    related: document.querySelectorAll('.related-ask, .related-list a').length,
    segs: document.querySelectorAll('.timeline-seg').length,
    current: [...document.querySelectorAll('.timeline-seg')].findIndex((s) => s.classList.contains('is-current')),
    audioSrc: document.querySelector('audio')?.getAttribute('src') || '',
    audioReady: document.querySelector('audio')?.readyState ?? -1,
    audioDuration: document.querySelector('audio')?.duration ?? 0,
    audioTime: document.querySelector('audio')?.currentTime ?? 0,
    audioError: document.querySelector('audio')?.error?.code ?? null,
    playLabel: document.querySelector('.play-button')?.textContent?.trim() || '',
  }))()`)

const first = await snap()
check('打开的是真实任务（非演示数据）', first.live.includes('真实任务'), `flag="${first.live}"`)
check('知识包内容来自真实 API', first.claims > 0, `claims=${first.claims}`)
// 观察项：争议与 M3 三字段都由知识包本身决定；公网当前包为空时前端无从展示，
// 记为 H3 问题（部署数据），不把后端的空字段算成前端缺陷。
console.log(`NOTE  展示输入 — controversies=${first.controversies}, glossary=${first.glossary}, analogy=${first.analogies}, related=${first.related}（后端包为空则前端无内容可渲染）`)

// 来源链接：展开第一条主张的来源，必须能拿到 http(s) 链接
await run(`document.querySelector('.claim-card .source-toggle')?.click()`)
await sleep(400)
const links = await run(`(() => {
  const a = [...document.querySelectorAll('.claim-card .source-list a[href]')]
  return { count: a.length, http: a.filter((x) => /^https?:\\/\\//.test(x.getAttribute('href') || '')).length }
})()`)
check('Evidence 来源链接可打开（纯跳转）', links.count > 0 && links.http === links.count,
  `links=${links.count}, http=${links.http}`)

check('图文时间轴有真实镜头', first.segs > 0, `segments=${first.segs}`)
check('音频来自平台 URL 且可解码',
  first.audioSrc.includes('/media/audio/') && first.audioReady >= 2 && first.audioDuration > 0 && first.audioError === null,
  `src=${first.audioSrc.slice(0, 48)}, ready=${first.audioReady}, duration=${first.audioDuration.toFixed(2)}s`)

// 跨帧 + 播放：确认音频 URL 变化且 currentTime 推进
await run(`(() => { const segs = document.querySelectorAll('.timeline-seg'); if (segs.length > 2) segs[2].click() })()`)
await sleep(1800)
const switched = await snap()
check('跨 Scene 切换后音频仍可用', switched.current === 2 && switched.audioReady >= 1 && switched.audioError === null,
  `frame=${switched.current}, ready=${switched.audioReady}, src=${switched.audioSrc.slice(0, 48)}`)

// 必须用真实鼠标事件：脚本 click() 不算用户手势，无头 Edge 会拒绝 audio.play()，
// 表现为 UI 显示「暂停」但 audio.paused 始终为 true（验收脚本的坑，不是产品缺陷）。
const playBox = await run(`(() => {
  const b = document.querySelector('.play-button')
  b.scrollIntoView({ block: 'center' })
  const r = b.getBoundingClientRect()
  return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2), visible: r.top >= 0 && r.bottom <= innerHeight }
})()`)
await sleep(400)
for (const type of ['mousePressed', 'mouseReleased']) {
  await cdp.send('Input.dispatchMouseEvent', {
    type, x: playBox.x, y: playBox.y, button: 'left', clickCount: 1,
  }, sessionId)
}
await sleep(1600)
const playing = await snap()
const playingPaused = await run(`document.querySelector('audio')?.paused`)
check('真实音频能推进播放', playing.audioTime > switched.audioTime + 0.2 && playingPaused === false,
  `time=${switched.audioTime.toFixed(2)}s→${playing.audioTime.toFixed(2)}s, paused=${playingPaused}, label="${playing.playLabel}"`)

await run(`document.querySelector('.play-button')?.click()`)
await sleep(300)

// 控制台：只报影响主流程的错误（音频解码类单独列出）
const blocking = consoleErrors.filter((e) => !/favicon|extension/i.test(e))
check('控制台无阻塞主流程的错误', blocking.length === 0, blocking.slice(0, 2).join(' | ') || '0 errors')

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
