// 最小连通性验证：打开 1f 任务页，确认能读到播放器 DOM 与场景数。
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
console.log('Browser:', version.Browser)
const cdp = await CDP.connect(version.webSocketDebuggerUrl)

const url = process.argv[2] || 'http://47.238.165.6:8000/app/?task_id=task_1f_broken_audio'
const { sessionId } = await newPage(cdp, url)
await waitReady(cdp, sessionId)
// 等 React 挂载 + getResult 回来
await sleep(4000)

const info = await evaluate(cdp, sessionId, `(() => {
  const q = (s) => document.querySelector(s)
  const audios = [...document.querySelectorAll('audio')]
  return {
    title: q('h1.question')?.textContent || q('h1')?.textContent || null,
    hasPlayer: !!q('.player-shell, .player, main'),
    audioCount: audios.length,
    audioSrc: audios[0]?.currentSrc || audios[0]?.src || null,
    statusText: q('.audio-fallback, .audio-status, [role=status]')?.textContent || null,
    timelineText: q('.timeline')?.textContent?.slice(0, 200) || null,
    bodyLen: document.body.innerText.length,
  }
})()`)
console.log(JSON.stringify(info, null, 2))
cdp.close()
