// H3 部署后复验：公网真实包 kp_6449947864 / 任务 task_306b114b 上验收
//   A 争议面板五项（标题描述、观点保留、Claim 定位、来源跳转、refutes 不混入支持证据）
//   B 三态追问（evidence / unknown 走公网真实模型；inference 走固定路径，标注契约验证）
//   C 五帧真实音频播放 / 拖动 / 跨帧切换 + 时间轴对齐
// 用法：node scripts/verify-h3.mjs "<带 task_id 的 /app/ 地址>"
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL = process.argv[2] || 'http://47.238.165.6:8000/app/?task_id=task_306b114b'
const API = 'http://47.238.165.6:8000'
const PKG_ID = 'kp_6449947864'

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await cdp.send('Network.enable', {}, sessionId)
const calls = []
cdp.on('Network.requestWillBeSent', (p) => {
  if (p.request.url.includes('/questions')) calls.push(p.request.postData || '')
})
const consoleErrors = []
cdp.on('Runtime.exceptionThrown', (p) => consoleErrors.push(p.exceptionDetails?.text || 'exception'))
cdp.on('Log.entryAdded', (p) => { if (p.entry?.level === 'error') consoleErrors.push(p.entry.text || 'log') })
await cdp.send('Runtime.enable', {}, sessionId)
await cdp.send('Log.enable', {}, sessionId)
await waitReady(cdp, sessionId)
await sleep(5000)

const run = (e) => evaluate(cdp, sessionId, e)
const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}
const note = (name, detail) => console.log(`NOTE  ${name}  — ${detail}`)

// 真值取自后端包与任务结果
const pkg = (await (await fetch(`${API}/api/v1/packages/${PKG_ID}`)).json()).data
const task = (await (await fetch(`${API}/api/v1/generations/task_306b114b/result`)).json()).data
const scenes = task.script.scenes
const health = (await (await fetch(`${API}/api/v1/health`)).json()).data

console.log('===== 前置：health 与包数据 =====')
check('features.dialogue=true', health.features.dialogue === true, `dialogue=${health.features.dialogue}`)
check('包数据齐全（争议/术语/类比/关联问题）',
  (pkg.controversies?.length ?? 0) > 0 && (pkg.glossary?.length ?? 0) > 0 &&
  pkg.analogy && (pkg.related_questions?.length ?? 0) > 0,
  `controversies=${pkg.controversies?.length}, glossary=${pkg.glossary?.length}, analogy=${!!pkg.analogy}, related=${pkg.related_questions?.length}`)

console.log('\n===== A 争议面板 =====')
const c = pkg.controversies[0]
const a = await run(`(() => ({
  count: document.querySelectorAll('.controversy-card').length,
  title: document.querySelector('.controversy-toggle')?.textContent?.trim() || '',
  desc: document.querySelector('.controversy-desc')?.textContent?.trim() || '',
  viewCount: document.querySelectorAll('.viewpoint').length,
  positions: [...document.querySelectorAll('.viewpoint-position')].map(x => x.textContent.trim()),
  claimCards: [...document.querySelectorAll('.claim-card .claim-text')].map(x => x.textContent.trim()),
}))()`)
check('A1 标题与描述正确显示',
  a.count === 1 && a.title.includes(c.title) && a.desc === c.description,
  `title="${a.title.slice(0, 24)}…", desc 一致=${a.desc === c.description}`)
check('A2 观点逐条列出不抹平（支持/质疑双方都在）',
  a.viewCount === c.viewpoints.length && a.positions.length === c.viewpoints.length,
  `viewpoints=${a.viewCount}/${c.viewpoints.length}, positions=${a.positions.join(' | ')}`)
// 低可信一方默认收起、点开可看原因
const weakBefore = await run(`(() => ({
  weak: document.querySelectorAll('.viewpoint-weak').length,
  details: document.querySelectorAll('.viewpoint-detail').length,
  tags: [...document.querySelectorAll('.weak-tag')].map(x => x.textContent.trim()),
}))()`)
const toggleLabels = await run(`[...document.querySelectorAll('.viewpoint-toggle')].map(x => x.textContent.trim())`)
await run(`document.querySelectorAll('.viewpoint-toggle')[0]?.click()`)
await sleep(400)
const detailOpen = await run(`(() => ({
  details: document.querySelectorAll('.viewpoint-detail').length,
  reason: document.querySelector('.collapse-reason')?.textContent?.trim() || '',
  claimText: document.querySelector('.viewpoint-claim-text')?.textContent?.trim() || '',
}))()`)
check('A2b 低可信方默认收起、点开看原因',
  weakBefore.details === 0 && detailOpen.details >= 1 && detailOpen.reason.includes('收起原因'),
  `weak=${weakBefore.weak}, 收起时详情=${weakBefore.details}, 点开后=${detailOpen.details}, reason="${detailOpen.reason.slice(0, 24)}…"`)
// A3 观点关联 Claim 能定位到正文：展开后观点里的 claim 文本应能在正文 claim-card 找到
const a3 = await run(`(() => {
  const texts = [...document.querySelectorAll('.viewpoint-claim-text')].map(x => x.textContent.trim())
  const cards = [...document.querySelectorAll('.claim-card .claim-text')].map(x => x.textContent.trim())
  return texts.map(t => ({ t, inBody: cards.some(c => c === t || c.includes(t) || t.includes(c)) }))
})()`)
check('A3 观点关联 Claim 可在正文定位',
  a3.length > 0 && a3.every(x => x.inBody),
  `匹配 ${a3.filter(x => x.inBody).length}/${a3.length} 条`)
// A4 Evidence 来源可跳转（纯 http(s)，target=_blank，无 onClick）
const a4 = await run(`(() => {
  const links = [...document.querySelectorAll('.viewpoint-detail .source-title a[href]')]
  return { count: links.length, http: links.filter(x => /^https?:\\/\\//.test(x.getAttribute('href') || '')).length,
    blank: links.filter(x => x.getAttribute('target') === '_blank').length,
    onClick: links.filter(x => x.hasAttribute('onclick')).length }
})()`)
check('A4 Evidence 来源可跳转（纯跳转不触发检索）',
  a4.count > 0 && a4.http === a4.count && a4.blank === a4.count && a4.onClick === 0,
  `links=${a4.count}, http=${a4.http}, blank=${a4.blank}, onClick=${a4.onClick}`)
// A5 refutes 材料不得出现在「支持答案的证据」列表：展开双方观点，
//    每方来源带 relation 标签；反驳方(ev_zh_0020)应标「反驳」而非「支持」。
await run(`document.querySelectorAll('.viewpoint-toggle')[1]?.click()`)
await sleep(400)
const a5 = await run(`(() => {
  const items = [...document.querySelectorAll('.viewpoint-detail .source-item')].map(x => ({
    rel: x.querySelector('.relation')?.textContent?.trim() || '',
    href: x.querySelector('a[href]')?.getAttribute('href') || '',
    title: x.querySelector('a[href]')?.textContent?.trim() || '',
  }))
  return items
})()`)
const refuteItems = a5.filter(x => x.rel === '反驳')
const supportItems = a5.filter(x => x.rel === '支持')
// ev_zh_0020（搜狐 917982578）对该 cl 是 refutes，必须标「反驳」，绝不能混入「支持」列表
const refuteUrl = '917982578'
const refuteMarkedRight = refuteItems.some(x => x.href.includes(refuteUrl))
const refuteInSupport = supportItems.some(x => x.href.includes(refuteUrl))
check('A5 refutes 材料标为「反驳」、不混入「支持」',
  refuteItems.length > 0 && refuteMarkedRight && !refuteInSupport,
  `反驳=${refuteItems.length} 条(${refuteItems.map(x => x.title.slice(0, 12)).join('/')}), 反驳材料误入支持=${refuteInSupport}`)
note('A5 补充', `ev_zh_0020 对该 cl 是 refutes、对其它 cl 是 supports；争议面板按 claim 逐条标注，未把它当支持证据`)

console.log('\n===== B 三态追问 =====')
async function ask(question) {
  await run(`(() => {
    const input = document.querySelector('.question-form input')
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    setter.call(input, ${JSON.stringify(question)})
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })()`)
  await sleep(120)
  await run(`document.querySelector('.question-form button')?.click()`)
  await sleep(3500)
  return run(`(() => {
    const box = document.querySelector('.answer-view')
    if (!box) return { missing: true }
    return {
      kind: box.getAttribute('data-grounding') || '',
      badge: box.querySelector('.grounding-badge')?.textContent?.trim() || '',
      warning: box.querySelector('.inference-warning')?.textContent?.trim() || '',
      notice: box.querySelector('.unknown-notice')?.textContent?.trim() || '',
      caption: box.querySelector('.source-caption')?.textContent?.trim() || '',
      note: box.querySelector('.grounding-note')?.textContent?.trim() || '',
      evidenceItems: box.querySelectorAll('.answer-evidence-list li').length,
      claims: box.querySelectorAll('.answer-claim-list li').length,
      sources: box.querySelectorAll('.answer-sources li a[href]').length,
      text: box.querySelector('.answer-text')?.textContent?.trim().slice(0, 40) || '',
    }
  })()`)
}
const ev = await ask('月亮为什么跟着人走')
check('B-evidence 标「有依据」并展示支持性证据',
  ev.kind === 'evidence' && ev.badge.includes('有依据') && ev.evidenceItems > 0,
  `badge="${ev.badge}", evidence=${ev.evidenceItems}, claims=${ev.claims}`)
const unk = await ask('云挡住月亮时还会跟着走吗')
const unknownHonest = /无法回答|没有足够依据/.test(unk.notice) || unk.note.includes('无法回答')
check('B-unknown 标「暂无依据」、明说无法回答、不渲染来源',
  unk.kind === 'unknown' && unk.badge.includes('暂无依据') && unknownHonest && unk.sources === 0,
  `badge="${unk.badge}", notice="${unk.notice}", note="${unk.note}", sources=${unk.sources}`)
check('B 追问真实打到后端', calls.length >= 2, `requests=${calls.length}`)
note('B-inference', '固定路径 kp_6407973743 + 猫钻纸箱… 走本地隔离进程（LLM_DISABLED=1），公网无此包；标注为契约验证，另行执行 verify-inference.mjs')

console.log('\n===== C 音频与播放器（五帧） =====')
// C1 五帧 URL / 时长 / 时间轴对齐（对照后端 /result）
const c1 = await run(`(() => ({
  segs: document.querySelectorAll('.timeline-seg').length,
  audioSrc: document.querySelector('audio')?.getAttribute('src') || '',
  ready: document.querySelector('audio')?.readyState ?? -1,
  duration: document.querySelector('audio')?.duration ?? 0,
  error: document.querySelector('audio')?.error?.code ?? null,
}))()`)
check('C1 五帧真实音频、时间轴区间对齐',
  c1.segs === scenes.length && c1.audioSrc === scenes[0].audio_url &&
  Math.abs(c1.duration * 1000 - scenes[0].audio_duration_ms) <= 50 && c1.error === null,
  `segs=${c1.segs}/${scenes.length}, src=${c1.audioSrc}, duration=${c1.duration.toFixed(2)}s vs ${scenes[0].audio_duration_ms}ms`)

// C2 跨帧切换 + 时间轴对齐（逐帧核对 duration 与窗口）
const align = []
for (let i = 0; i < scenes.length; i++) {
  if (i > 0) {
    await run(`document.querySelectorAll('.timeline-seg')[${i}]?.click()`)
    await sleep(1200)
  }
  const s = await run(`(() => ({
    src: document.querySelector('audio')?.getAttribute('src') || '',
    dur: document.querySelector('audio')?.duration ?? 0,
    err: document.querySelector('audio')?.error?.code ?? null,
    current: [...document.querySelectorAll('.timeline-seg')].findIndex(x => x.classList.contains('is-current')),
  }))()`)
  align.push({ i, ok: s.src === scenes[i].audio_url && Math.abs(s.dur * 1000 - scenes[i].audio_duration_ms) <= 50 && s.err === null && s.current === i,
    dur: Math.round(s.dur * 1000), want: scenes[i].audio_duration_ms, src: s.src })
}
check('C2 逐帧 URL/时长/时间轴对齐', align.every(x => x.ok),
  align.map(x => `#${x.i}:${x.dur}/${x.want}${x.ok ? '' : '✗'}`).join(' '))

// C3 拖动（seek）+ 真实鼠标点击播放（脚本 click 不算用户手势，无头 Edge 会拒 audio.play）
await run(`document.querySelectorAll('.timeline-seg')[0]?.click()`)
await sleep(900)
const seekOk = await run(`(() => { const a = document.querySelector('audio'); if (!a || a.readyState < 1) return false; a.currentTime = 4; return Math.abs(a.currentTime - 4) < 0.5 })()`)
check('C3 拖动定位（seek）有效', seekOk === true, `seek to 4s ok=${seekOk}`)
const playBox = await run(`(() => {
  const b = document.querySelector('.play-button')
  b.scrollIntoView({ block: 'center' })
  const r = b.getBoundingClientRect()
  return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) }
})()`)
await sleep(300)
for (const type of ['mousePressed', 'mouseReleased']) {
  await cdp.send('Input.dispatchMouseEvent', { type, x: playBox.x, y: playBox.y, button: 'left', clickCount: 1 }, sessionId)
}
await sleep(1500)
const playState = await run(`(() => ({ t: document.querySelector('audio')?.currentTime ?? 0, paused: document.querySelector('audio')?.paused }))()`)
check('C4 真实音频能播放推进', playState.t > 4.2 && playState.paused === false,
  `t=4→${playState.t.toFixed(2)}s, paused=${playState.paused}`)
await run(`document.querySelector('.play-button')?.click()`)

const blocking = consoleErrors.filter((e) => !/favicon|extension/i.test(e))
check('C5 控制台无阻塞主流程的错误', blocking.length === 0, blocking.slice(0, 2).join(' | ') || '0 errors')

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
