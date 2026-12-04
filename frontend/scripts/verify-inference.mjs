// inference 演示路径的浏览器验收（确定性路径）。
//
// 验的是：grounding 判定 → API 契约 → 前端渲染。
// 不是「模型推断能力」—— 这一轮用 LLM_DISABLED=1 的固定文案，
// 目的是让断言可重复。真实模型表现另有记录。
//
// 用法：
//   node scripts/verify-inference.mjs "<app-url>" "<问题>"
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL = process.argv[2]
const QUESTION = process.argv[3]
if (!APP_URL || !QUESTION) {
  console.error('用法: node scripts/verify-inference.mjs "<app-url>" "<问题>"')
  process.exit(2)
}

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await cdp.send('Network.enable', {}, sessionId)

const responses = []
cdp.on('Network.responseReceived', (p) => {
  if (p.response.url.includes('/questions')) responses.push(p.response.status)
})
await waitReady(cdp, sessionId)
await sleep(2000)

const run = (e) => evaluate(cdp, sessionId, e)
const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

await run(`(() => {
  const input = document.querySelector('.question-form input')
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
  setter.call(input, ${JSON.stringify(QUESTION)})
  input.dispatchEvent(new Event('input', { bubbles: true }))
})()`)
await sleep(150)
await run(`document.querySelector('.question-form button')?.click()`)
await sleep(3000)

const view = await run(`(() => {
  const box = document.querySelector('.answer-view')
  if (!box) return { missing: true }
  return {
    kind: box.getAttribute('data-grounding'),
    badge: box.querySelector('.grounding-badge')?.textContent?.trim() || '',
    note: box.querySelector('.grounding-note')?.textContent?.trim() || '',
    warning: box.querySelector('.inference-warning')?.textContent?.trim() || '',
    evidenceItems: box.querySelectorAll('.answer-evidence-list li').length,
    claimItems: box.querySelectorAll('.answer-claim-list li').length,
    caption: box.querySelector('.source-caption')?.textContent?.trim() || '',
  }
})()`)

check('请求成功', responses.length >= 1 && responses.every((s) => s === 200), `status=${responses.join(',')}`)
check('grounding 显示为推断', view.kind === 'inference' && view.badge.includes('推断'), `badge="${view.badge}"`)
check('展示推断警示', view.warning.includes('不是已证实的事实'), `warning="${view.warning.slice(0, 20)}…"`)
check('不渲染支持性证据列表', view.evidenceItems === 0, `evidenceItems=${view.evidenceItems}`)
check('展示可参考的 Claim 依据', view.claimItems > 0, `claimItems=${view.claimItems}`)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
