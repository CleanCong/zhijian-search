// B-M2-1e 真实验收：播放控制全链路（播放 / 暂停 / 拖动跨帧 / 点选帧 / 播完末帧）。
// 用 CDP 驱动真实 Edge 打开公网任务页，直接读 <audio>.currentTime + 当前帧 start_ms
// 换算全局位置，逐操作重复 5 次，检查位置偏差 < 100ms。
// 另附 1b 的浏览器复核：刷新后从 ?task_id= 恢复并回到第 0 帧。
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const TASK_ID = process.env.TASK_ID || 'task_1f_broken_audio'
const BASE = 'http://47.238.165.6:8000'
const APP_URL = process.argv[2] || `${BASE}/app/?task_id=${TASK_ID}`
const LIMIT_MS = 100
const REPEAT = 5

const api = await (await fetch(`${BASE}/api/v1/generations/${TASK_ID}/result`)).json()
const script = api.data?.script
const scenes = script?.scenes || []
if (!scenes.length) throw new Error(`no script scenes for ${TASK_ID}`)

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await waitReady(cdp, sessionId)
await sleep(4000)

const results = []
const check = (name, deviations, detail = '') => {
  const valid = deviations.length === REPEAT && deviations.every((d) => Number.isFinite(d))
  const max = valid ? Math.max(...deviations) : NaN
  const pass = valid && max < LIMIT_MS
  results.push({ name, pass, max })
  const list = deviations.map((d) => Math.round(d)).join('/')
  console.log(
    `${pass ? 'PASS' : 'FAIL'}  ${name}  — 5 次偏差(ms)=${list}，最大=${Math.round(max)}ms` +
      (detail ? `，${detail}` : ''),
  )
}

// 页面内一次性取出音频与播放器可观测状态（含同一时刻的墙钟，减少往返误差）。
const snap = () =>
  evaluate(
    cdp,
    sessionId,
    `(() => {
      const audio = document.querySelector('audio')
      const segs = [...document.querySelectorAll('.timeline-seg')]
      return {
        now: Date.now(),
        src: audio?.getAttribute('src') || null,
        currentTimeMs: audio ? Math.round(audio.currentTime * 1000) : null,
        durationMs: audio && Number.isFinite(audio.duration) ? Math.round(audio.duration * 1000) : null,
        paused: audio?.paused ?? null,
        readyState: audio?.readyState ?? null,
        frame: segs.findIndex((s) => s.classList.contains('is-current')),
        frameText: document.querySelector('.frame-count')?.textContent?.trim() || null,
        playLabel: document.querySelector('.play-button')?.textContent?.trim() || null,
        status: document.querySelector('.audio-status')?.getAttribute('data-status') || null,
        timeText: document.querySelector('.time-readout')?.textContent?.trim() || null,
      }
    })()`,
  )

const positionOf = (s) =>
  s.frame < 0 || !scenes[s.frame] ? NaN : scenes[s.frame].start_ms + (s.currentTimeMs ?? 0)

const clickFrame = (n) =>
  evaluate(
    cdp,
    sessionId,
    `(() => { document.querySelectorAll('.timeline-seg')[${n - 1}]?.click(); return true })()`,
  )
const clickPlay = () =>
  evaluate(cdp, sessionId, `(() => { document.querySelector('.play-button')?.click(); return true })()`)

// 等待目标帧音频可播（canplay 已把状态机切到 playing，此时不显示 .audio-status）。
async function waitAudioReady(n, timeoutMs = 12000) {
  const expected = scenes[n - 1].audio_url
  const deadline = Date.now() + timeoutMs
  let last
  while (Date.now() < deadline) {
    last = await snap()
    if (last.src === expected && last.readyState >= 3 && last.status === null) return last
    if (last.status === 'failed' || last.status === 'unsupported') {
      throw new Error(`frame ${n} audio ${last.status}: ${JSON.stringify(last)}`)
    }
    await sleep(100)
  }
  throw new Error(`frame ${n} audio not ready: ${JSON.stringify(last)}`)
}

const gotoFrame = async (n) => {
  await clickFrame(n)
  return waitAudioReady(n)
}

async function ensurePaused() {
  const s = await snap()
  if (s.playLabel === '暂停') await clickPlay()
}
async function ensurePlaying() {
  const s = await snap()
  if (s.playLabel === '播放') await clickPlay()
}

console.log(`页面：${APP_URL}`)
console.log(`脚本：${scenes.length} 帧，总时长 ${script.total_duration_ms}ms，阈值 ${LIMIT_MS}ms × ${REPEAT} 次\n`)

// —— 操作 1：播放（从当前帧对应偏移起，且音频按真实速率推进）——
const playStartDev = []
const playRateDev = []
for (let i = 0; i < REPEAT; i++) {
  await ensurePaused()
  await gotoFrame(2) // 第 2 帧起点 6384ms，非 0，能测出「误用全局时间」的退化；跳过坏帧 3
  await clickPlay()
  const start = await snap()
  playStartDev.push(Math.abs(positionOf(start) - scenes[1].start_ms))
  // 启动延迟（play() promise + 解码缓冲）不属于「位置偏差」，
  // 等音频真正开始推进后再取速率基准，否则会把浏览器启动时间误算成同步误差。
  const startedBy = Date.now() + 5000
  while (Date.now() < startedBy) {
    const s = await snap()
    if (s.paused === false && s.currentTimeMs > 50) break
    await sleep(50)
  }
  const a = await snap()
  await sleep(700)
  const b = await snap()
  playRateDev.push(Math.abs(positionOf(b) - positionOf(a) - (b.now - a.now)))
}
check('播放：从当前帧偏移起播', playStartDev)
check('播放：音频按真实速率推进', playRateDev)

// —— 操作 2：暂停（音频与计时器都停，恢复不跳）——
const pauseDev = []
const resumeDev = []
for (let i = 0; i < REPEAT; i++) {
  await ensurePaused()
  await gotoFrame(1) // 每轮重置，避免播到坏帧 3
  await ensurePlaying()
  await sleep(300)
  await clickPlay()
  const a = await snap()
  await sleep(600)
  const b = await snap()
  pauseDev.push(Math.abs(positionOf(b) - positionOf(a)))
  await clickPlay()
  const c = await snap()
  resumeDev.push(Math.abs(positionOf(c) - positionOf(b)))
}
check('暂停：位置冻结', pauseDev)
check('暂停：恢复不跳', resumeDev)

// —— 操作 3：拖动/跨帧跳转（切到目标帧并 seek 到帧内偏移）——
const crossFrameDev = []
let crossFrameSrcOk = true
for (let i = 0; i < REPEAT; i++) {
  await ensurePaused()
  await gotoFrame(1)
  const s = await gotoFrame(4) // 第 4 帧起点 21384ms
  crossFrameDev.push(Math.abs(positionOf(s) - scenes[3].start_ms))
  if (s.src !== scenes[3].audio_url) crossFrameSrcOk = false
}
check('拖动/跨帧：切帧并 seek 到帧内偏移', crossFrameDev, `音频地址正确=${crossFrameSrcOk}`)

// —— 操作 4：点选某帧（立即回到该帧开头）——
const selectFrameDev = []
for (let i = 0; i < REPEAT; i++) {
  await gotoFrame(4)
  const s = await gotoFrame(1)
  selectFrameDev.push(Math.abs(positionOf(s) - scenes[0].start_ms))
}
check('点选某帧：回到该帧开头', selectFrameDev)

// —— 操作 5：播完最后一帧（停住、不循环、不回第一帧）——
const endDev = []
let endStopped = true
for (let i = 0; i < REPEAT; i++) {
  await ensurePaused()
  await gotoFrame(4)
  // 加速：把末帧音频定位到结尾前 0.5s，再让它自然播放到 ended。
  await evaluate(
    cdp,
    sessionId,
    `(() => { const a = document.querySelector('audio'); a.currentTime = Math.max(0, a.duration - 0.5); return true })()`,
  )
  await sleep(120)
  await ensurePlaying()
  let ended = null
  const deadline = Date.now() + 7000
  while (Date.now() < deadline) {
    const s = await snap()
    if (s.playLabel === '播放' && s.paused === true) {
      ended = s
      break
    }
    await sleep(100)
  }
  if (!ended) {
    endDev.push(NaN)
    endStopped = false
    continue
  }
  endDev.push(Math.abs(positionOf(ended) - script.total_duration_ms))
  await sleep(700)
  const after = await snap()
  if (after.frame !== 3 || after.playLabel !== '播放' || Math.abs(positionOf(after) - positionOf(ended)) >= LIMIT_MS) {
    endStopped = false
  }
}
check('播完末帧：停在结尾', endDev, `不循环/不回第一帧=${endStopped}`)

// —— 附加：1b 浏览器复核 ——
await ensurePaused()
await gotoFrame(4)
await evaluate(cdp, sessionId, `(() => { document.querySelector('audio').currentTime = 3; return true })()`)
await sleep(200)
const beforeReload = await snap()
await cdp.send('Page.reload', {}, sessionId)
await waitReady(cdp, sessionId)
await sleep(4500)
const afterReload = await snap()
const restoreOk =
  afterReload.frame === 0 &&
  afterReload.src === scenes[0].audio_url &&
  afterReload.playLabel === '播放' &&
  Math.abs(positionOf(afterReload) - scenes[0].start_ms) < LIMIT_MS
results.push({ name: '1b 附加：刷新从 URL 恢复并回第 0 帧', pass: restoreOk, max: null })
console.log(
  `${restoreOk ? 'PASS' : 'FAIL'}  1b 附加：刷新从 URL 恢复并回第 0 帧  — ` +
    `刷新前 frame=${beforeReload.frame} pos=${positionOf(beforeReload)}ms，` +
    `刷新后 frame=${afterReload.frame} pos=${positionOf(afterReload)}ms src=${afterReload.src}`,
)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass)
console.log(`\n== 1e 结果：${results.length - failed.length}/${results.length} 通过 ==`)
if (failed.length) process.exitCode = 1
