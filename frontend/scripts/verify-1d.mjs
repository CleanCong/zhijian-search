// B-M2-1d 真实验收：真实音频与 Scene 时间轴对齐（≤100ms）。
// 两层验证：
//   ① 浏览器 HTMLAudioElement.duration 与 Scene.audio_duration_ms 对比（补 C 调研文档里缺的那一项）
//   ② 时间轴窗口 end_ms-start_ms 与 audio_duration_ms 对比 + 帧间连续性 + 音频ended到切帧的延迟
// 用 CDP 驱动真实 Edge 打开公网任务页，坏帧跳过（其地址不存在，不是真实音频）。
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const TASK_ID = process.env.TASK_ID || 'task_1f_broken_audio'
const BASE = 'http://47.238.165.6:8000'
const APP_URL = process.argv[2] || `${BASE}/app/?task_id=${TASK_ID}`
const LIMIT_MS = 100

const api = await (await fetch(`${BASE}/api/v1/generations/${TASK_ID}/result`)).json()
const script = api.data?.script
const scenes = script?.scenes || []
if (!scenes.length) throw new Error(`no script scenes for ${TASK_ID}`)
// 1f 任务中 order=2 的地址是故意损坏的占位，不是真实音频，排除在对齐验收之外。
const realScenes = scenes.filter((s) => s.audio_url && !/NOT_EXIST|DOES_NOT_EXIST/i.test(s.audio_url))

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await waitReady(cdp, sessionId)
await sleep(4000)

const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

const snap = () =>
  evaluate(
    cdp,
    sessionId,
    `(() => {
      const a = document.querySelector('audio')
      const segs = [...document.querySelectorAll('.timeline-seg')]
      return {
        src: a?.getAttribute('src') || null,
        durationMs: a && Number.isFinite(a.duration) ? Math.round(a.duration * 1000) : null,
        currentTimeMs: a ? Math.round(a.currentTime * 1000) : null,
        readyState: a?.readyState ?? null,
        paused: a?.paused ?? null,
        frame: segs.findIndex((s) => s.classList.contains('is-current')),
        playLabel: document.querySelector('.play-button')?.textContent?.trim() || null,
        status: document.querySelector('.audio-status')?.getAttribute('data-status') || null,
      }
    })()`,
  )

const clickFrame = (n) =>
  evaluate(cdp, sessionId, `(() => { document.querySelectorAll('.timeline-seg')[${n - 1}]?.click(); return true })()`)
const clickPlay = () =>
  evaluate(cdp, sessionId, `(() => { document.querySelector('.play-button')?.click(); return true })()`)

async function waitAudioReady(n, timeoutMs = 12000) {
  const expected = scenes[n - 1].audio_url
  await sleep(200) // 给 React 一次渲染，避免在旧帧状态上开始轮询
  const deadline = Date.now() + timeoutMs
  let last
  while (Date.now() < deadline) {
    last = await snap()
    if (last.src === expected && last.readyState >= 3 && last.durationMs && last.status === null) return last
    if (last.status === 'failed' || last.status === 'unsupported') break
    await sleep(100)
  }
  throw new Error(`frame ${n} not ready: ${JSON.stringify(last)}`)
}

const ensurePaused = async () => {
  if ((await snap()).playLabel === '暂停') await clickPlay()
}

console.log(`页面：${APP_URL}`)
console.log(`脚本：${scenes.length} 帧，真实音频 ${realScenes.length} 段，阈值 ${LIMIT_MS}ms\n`)

// —— ① 浏览器解码时长 vs 后端 audio_duration_ms ——
console.log('① 浏览器 audio.duration 与 Scene.audio_duration_ms 对比')
for (const scene of realScenes) {
  await ensurePaused()
  await clickFrame(scene.order + 1)
  const s = await waitAudioReady(scene.order + 1)
  const dev = Math.abs(s.durationMs - scene.audio_duration_ms)
  check(
    `order=${scene.order} ${scene.audio_url.split('/').pop()}`,
    dev <= LIMIT_MS,
    `浏览器=${s.durationMs}ms，后端=${scene.audio_duration_ms}ms，偏差=${dev}ms`,
  )
}

// —— ② 时间轴窗口与音频时长一致，且帧间连续 ——
console.log('\n② Scene 时间轴窗口与 audio_duration_ms 一致性')
let timelineOk = true
for (const scene of realScenes) {
  const window = scene.end_ms - scene.start_ms
  const dev = Math.abs(window - scene.audio_duration_ms)
  if (dev > LIMIT_MS) timelineOk = false
  console.log(`   order=${scene.order} 窗口=${window}ms 音频=${scene.audio_duration_ms}ms 偏差=${dev}ms`)
}
check('时间轴窗口 = 真实音频时长', timelineOk)

let continuous = scenes.every((s, i) => s.start_ms === (i === 0 ? 0 : scenes[i - 1].end_ms))
continuous = continuous && scenes[scenes.length - 1].end_ms === script.total_duration_ms
check('帧间连续、末帧 end_ms = total_duration_ms', continuous, `total=${script.total_duration_ms}ms`)

// —— ③ 音频 ended 到界面切帧的延迟（播放器换算叠加）——
console.log('\n③ 音频 ended → 界面切帧延迟')
await ensurePaused()
await clickFrame(1)
await waitAudioReady(1)
await evaluate(
  cdp,
  sessionId,
  `(() => {
    const a = document.querySelector('audio')
    window.__d1probe = { injectedAt: performance.now() }
    // 用 rAF 轮询 audio 走到末尾的时刻（≈ ended），绕开 React 重挂载导致 ended 监听丢失的问题。
    const tick = () => {
      const cur = document.querySelector('audio')
      if (cur && Number.isFinite(cur.duration) && cur.currentTime >= cur.duration - 0.02 && window.__d1probe.reachedAt == null) {
        window.__d1probe.reachedAt = performance.now()
      }
      if (window.__d1probe.switchAt == null) requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
    const obs = new MutationObserver(() => {
      const cur = [...document.querySelectorAll('.timeline-seg')].findIndex((s) => s.classList.contains('is-current'))
      if (cur === 1 && window.__d1probe.switchAt == null) window.__d1probe.switchAt = performance.now()
    })
    obs.observe(document.querySelector('.timeline'), { attributes: true, subtree: true, attributeFilter: ['class'] })
    a.currentTime = Math.max(0, a.duration - 0.4)
    return true
  })()`,
)
await sleep(100)
// 真实鼠标事件才算用户手势；脚本 click() 在无头 Edge 会被自动播放策略拦截，
// 导致音频停在 paused=true，rAF 探针永远等不到 ended。
const playBox = await evaluate(cdp, sessionId, `(() => {
  const b = document.querySelector('.play-button')
  b.scrollIntoView({ block: 'center' })
  const r = b.getBoundingClientRect()
  return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }
})()`)
await sleep(300)
for (const type of ['mousePressed', 'mouseReleased']) {
  await cdp.send('Input.dispatchMouseEvent', {
    type, x: playBox.x, y: playBox.y, button: 'left', clickCount: 1,
  }, sessionId)
}
let probe = null
const deadline = Date.now() + 6000
while (Date.now() < deadline) {
  probe = await evaluate(cdp, sessionId, 'window.__d1probe')
  if (probe?.switchAt != null) break
  await sleep(50)
}
const switchDev = probe?.reachedAt != null && probe?.switchAt != null ? probe.switchAt - probe.reachedAt : NaN
console.log(`   probe=${JSON.stringify(probe)}`)
check(
  '音频走到末尾后 100ms 内切到下一帧（字幕跟随音频）',
  Number.isFinite(switchDev) && switchDev >= 0 && switchDev <= LIMIT_MS,
  `末尾时刻=${Math.round(probe?.reachedAt ?? NaN)}ms, 切帧=${Math.round(probe?.switchAt ?? NaN)}ms, 延迟=${Math.round(switchDev)}ms`,
)
const after = await snap()
check('切帧后未停留在已结束的帧', after.frame === 1, `frame=${after.frame}, src=${after.src}`)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass)
console.log(`\n== 1d 结果：${results.length - failed.length}/${results.length} 通过 ==`)
if (failed.length) process.exitCode = 1
