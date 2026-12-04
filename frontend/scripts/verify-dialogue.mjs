// M3-4 联调验收：开关打开后，前端真的调后端、按三类 grounding 渲染。
//
// 覆盖三态，不只是 evidence / unknown：
//   包内问题   → 有依据 + 来源列表
//   有争议问题 → 推断 + 推断警示 + 不渲染"支持性证据"
//   包外问题   → 暂无依据 + 来源为空
//
// 断言的是「判定 → 契约 → 渲染」这条链。答案文本可以用降级文案
// （LLM_DISABLED=1）以便重复执行；真实模型下的表现另有运行记录。
//
// 用法：node scripts/verify-dialogue.mjs "<带 task_id 的 /app/ 地址>"
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL = process.argv[2]
if (!APP_URL) { console.error('需要传入带 task_id 的地址'); process.exit(2) }

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await cdp.send('Network.enable', {}, sessionId)

const calls = []
cdp.on('Network.requestWillBeSent', (p) => {
  if (p.request.url.includes('/questions')) calls.push(p.request.postData || '')
})
await waitReady(cdp, sessionId)
await sleep(2000)

const run = (e) => evaluate(cdp, sessionId, e)
const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

async function ask(question) {
  await run(`(() => {
    const input = document.querySelector('.question-form input')
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    setter.call(input, ${JSON.stringify(question)})
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })()`)
  await sleep(120)
  await run(`document.querySelector('.question-form button')?.click()`)
  await sleep(3000)
  return run(`(() => {
    const box = document.querySelector('.answer-view')
    if (!box) return { missing: true }
    return {
      kind: box.getAttribute('data-grounding') || '',
      badge: box.querySelector('.grounding-badge')?.textContent?.trim() || '',
      warning: box.querySelector('.inference-warning')?.textContent?.trim() || '',
      evidenceItems: box.querySelectorAll('.answer-evidence-list li').length,
      sources: box.querySelectorAll('.answer-sources li').length,
    }
  })()`)
}

// 1. 包内问题 → evidence
const grounded = await ask('机翼上下表面的压力差产生升力')
check('包内问题：标为有依据并渲染证据来源',
  grounded.kind === 'evidence' && grounded.badge.includes('有依据') && grounded.evidenceItems > 0,
  `badge="${grounded.badge}", evidence=${grounded.evidenceItems}`)

// 2. 有争议的主张 → inference
const inferred = await ask('伯努利原理')
check('推断：标为推断且给出推断警示',
  inferred.kind === 'inference' && inferred.badge.includes('推断') &&
  inferred.warning.includes('不是已证实的事实'),
  `badge="${inferred.badge}", warning="${inferred.warning.slice(0, 18)}…"`)
check('推断：evidence_ids 为空时不渲染成支持性证据',
  inferred.evidenceItems === 0,
  `evidenceItems=${inferred.evidenceItems}`)

// 3. 包外问题 → unknown
const off = await ask('西藏有哪些著名寺庙')
check('包外问题：标为暂无依据且不渲染来源',
  off.kind === 'unknown' && off.badge.includes('暂无依据') && off.sources === 0,
  `badge="${off.badge}", sources=${off.sources}`)

check('追问真的打到了后端', calls.length >= 3, `requests=${calls.length}`)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
