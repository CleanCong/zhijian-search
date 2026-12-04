// M3-4 联调验收：开关打开后，前端真的调后端、按三类 grounding 渲染。
// 零依赖，复用 cdp.mjs。用法：node scripts/verify-dialogue.mjs <app-url>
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
  await sleep(4000)
  return run(`(() => {
    const box = document.querySelector('.answer-view')
    return {
      text: box?.textContent || '',
      cls: box?.className || '',
      badge: box?.querySelector('.grounding-badge, .answer-grounding')?.textContent?.trim() || '',
      sources: box?.querySelectorAll('.answer-sources li, .answer-evidence li').length || 0,
    }
  })()`)
}

const grounded = await ask('为什么高原上煮不熟鸡蛋')
check('包内问题：渲染出答案且标为有依据',
  grounded.text.length > 20 && /evidence/.test(grounded.cls) &&
  (grounded.badge.includes('有依据') || grounded.text.includes('有依据')),
  `badge="${grounded.badge}", sources=${grounded.sources}`)

const off = await ask('西藏有哪些著名寺庙')
check('包外问题：标为暂无依据且不渲染证据',
  /unknown/.test(off.cls) && (off.badge.includes('暂无依据') || off.text.includes('暂无依据')) && off.sources === 0,
  `badge="${off.badge}", sources=${off.sources}`)

check('追问真的打到了后端', calls.length >= 2, `requests=${calls.length}`)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
