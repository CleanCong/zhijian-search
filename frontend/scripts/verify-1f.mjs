// B-M2-1f 真实验收：单帧音频失败隔离。
// 用 CDP 驱动真实 Edge 打开 1f 任务页，切到坏帧验证失败态，
// 再切回好帧验证不卡死、能继续。输出逐项 PASS/FAIL。
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL =
  process.argv[2] ||
  'http://47.238.165.6:8000/app/?task_id=task_1f_broken_audio'

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId } = await newPage(cdp, APP_URL)
await waitReady(cdp, sessionId)
await sleep(4000) // 等 React 挂载 + getResult + 首个 audio 事件

const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass, detail })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

// 读取播放器当前可观测状态
const snap = () =>
  evaluate(
    cdp,
    sessionId,
    `(() => {
      const status = document.querySelector('.audio-status')
      const audio = document.querySelector('audio')
      const segs = [...document.querySelectorAll('.timeline-seg')]
      return {
        frame: document.querySelector('.frame-count')?.textContent || null,
        status: status?.getAttribute('data-status') || null,
        statusText: status?.textContent?.trim() || null,
        retryBtn: !!status?.querySelector('.audio-retry'),
        audioSrc: audio?.getAttribute('src') || null,
        audioError: audio?.error ? { code: audio.error.code, message: audio.error.message } : null,
        audioReadyState: audio?.readyState ?? null,
        audioPaused: audio?.paused ?? null,
        segCount: segs.length,
      }
    })()`,
  )

// 点击第 N 帧（1-based）
const gotoFrame = (n) =>
  evaluate(
    cdp,
    sessionId,
    `(() => { document.querySelectorAll('.timeline-seg')[${n - 1}]?.click(); return true })()`,
  )

const initial = await snap()
check('页面加载出 4 帧时间轴', initial.segCount === 4, `segCount=${initial.segCount}`)
check('首帧用后端 audio_url', !!initial.audioSrc && initial.audioSrc.includes('/media/audio/'), initial.audioSrc || '')

// —— 坏帧（order 2 = 第 3 帧）——
await gotoFrame(3)
await sleep(1500)
const bad = await snap()
check(
  '第 3 帧触发 failed 失败态',
  bad.status === 'failed',
  `status=${bad.status}, statusText=${bad.statusText}, audioError=${JSON.stringify(bad.audioError)}`,
)
check('失败态显示「重试」按钮', bad.retryBtn === true, `retryBtn=${bad.retryBtn}`)
check('失败帧不白屏：仍有帧计数与字幕', !!bad.frame, `frame=${bad.frame}`)

// —— 失败后能否继续：点第 4 帧（好帧）——
await gotoFrame(4)
await sleep(2000)
const next = await snap()
check(
  '切到第 4 帧后音频恢复正常（不被坏帧卡死）',
  next.audioSrc?.includes('tts_fe44814783781d15') && next.status !== 'failed',
  `audioSrc=${next.audioSrc}, status=${next.status}, readyState=${next.audioReadyState}`,
)

// —— 再点第 1 帧（好帧）——
await gotoFrame(1)
await sleep(2000)
const first = await snap()
check(
  '切回第 1 帧音频正常',
  first.audioSrc?.includes('tts_f8e4caf7c2ffc513') && first.status !== 'failed',
  `audioSrc=${first.audioSrc}, status=${first.status}, readyState=${first.audioReadyState}`,
)

cdp.close()
const failed = results.filter((r) => !r.pass)
console.log(`\n== 1f 结果：${results.length - failed.length}/${results.length} 通过 ==`)
if (failed.length) process.exitCode = 1
