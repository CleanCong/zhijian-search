// M3 探索交互真实验收：用 CDP 驱动系统 Edge 打开本地前端，
// 验证五类可点开交互 + grounding 展示结构 + 开关关闭时不调用追问 API。
// 零依赖，不进入应用运行时。用法：node scripts/verify-m3.mjs [url]
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CDP_PORT = process.env.CDP_PORT || '9222'
const APP_URL = process.argv[2] || 'http://127.0.0.1:5173/'

const version = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`)).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)
const { sessionId, targetId } = await newPage(cdp, APP_URL)
await cdp.send('Network.enable', {}, sessionId)

const questionRequests = []
cdp.on('Network.requestWillBeSent', (params) => {
  if (params.request.url.includes('/questions')) questionRequests.push(params.request.url)
})

await waitReady(cdp, sessionId)
await sleep(1800) // 等 React 挂载 + health 请求返回

const results = []
const check = (name, pass, detail) => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}
const run = (expression) => evaluate(cdp, sessionId, expression)

// 1. 术语可点开：点开后出现包内关联说法
const glossaryBefore = await run(`document.querySelectorAll('.glossary-term').length`)
await run(`document.querySelector('.glossary-term')?.click()`)
await sleep(250)
const glossary = await run(`(() => ({
  expanded: document.querySelector('.glossary-term')?.getAttribute('aria-expanded'),
  claims: document.querySelectorAll('.glossary-claims li').length,
}))()`)
check('术语可点开并展示关联说法', glossaryBefore >= 3 && glossary.expanded === 'true' && glossary.claims > 0,
  `terms=${glossaryBefore}, expanded=${glossary.expanded}, claims=${glossary.claims}`)

// 2. 类比可点开：limitations 必须一起出现
await run(`document.querySelector('.analogy-toggle')?.click()`)
await sleep(250)
const analogy = await run(`(() => {
  const box = document.querySelector('.analogy-limitations')
  return { visible: !!box, text: box?.textContent || '' }
})()`)
check('类比可点开且显示「哪里不成立」', analogy.visible && analogy.text.includes('不成立'),
  `limitations=${analogy.text.slice(0, 34)}…`)

// 3. 争议可点开：整体折叠后再展开，双方观点保留
const viewpointsBefore = await run(`document.querySelectorAll('.viewpoint').length`)
await run(`document.querySelector('.controversy-toggle')?.click()`)
await sleep(200)
const collapsed = await run(`document.querySelectorAll('.controversy-card .viewpoints').length`)
await run(`document.querySelector('.controversy-toggle')?.click()`)
await sleep(200)
const reopened = await run(`document.querySelectorAll('.controversy-card .viewpoints').length`)
check('争议可点开收起且观点不丢失', viewpointsBefore >= 2 && collapsed === 0 && reopened >= 1,
  `viewpoints=${viewpointsBefore}, collapsed=${collapsed}, reopened=${reopened}`)

// 4. 证据可点开：来源列表 + 原文详情 + 可点开的 URL
await run(`document.querySelector('.claim-card .source-toggle')?.click()`)
await sleep(250)
const sources = await run(`(() => ({
  items: document.querySelectorAll('.claim-card .source-list .source-item').length,
  links: document.querySelectorAll('.claim-card .source-list a[href]').length,
  raw: document.querySelectorAll('.claim-card .source-raw').length,
}))()`)
await run(`document.querySelector('.claim-card .source-raw summary')?.click()`)
await sleep(200)
const rawOpen = await run(`document.querySelector('.claim-card .source-raw')?.open === true`)
check('证据可点开看原文与来源 URL', sources.items > 0 && sources.links > 0 && sources.raw > 0 && rawOpen,
  `items=${sources.items}, links=${sources.links}, raw=${sources.raw}, opened=${rawOpen}`)

// 5. 关联问题点击进入包内追问并预填，不创建新任务
const relatedText = await run(`document.querySelector('.related-ask')?.textContent?.trim() || ''`)
await run(`document.querySelector('.related-ask')?.click()`)
await sleep(300)
const inputValue = await run(`document.querySelector('.question-form input')?.value || ''`)
check('关联问题预填当前包内追问', relatedText.length > 0 && inputValue === relatedText.replace('→', '').trim(),
  `related="${relatedText}", input="${inputValue}"`)

// 6. 功能开关关闭时提交：显示未开放提示，不渲染假答案，不发 /questions 请求
await run(`document.querySelector('.question-form button')?.click()`)
await sleep(600)
const afterAsk = await run(`(() => ({
  note: document.querySelector('.question-block .question-note')?.textContent || '',
  answers: document.querySelectorAll('.answer-view').length,
}))()`)
check('开关关闭时不调用 API、不伪造答案', afterAsk.note.includes('尚未开放') && afterAsk.answers === 0 && questionRequests.length === 0,
  `note="${afterAsk.note.slice(0, 24)}…", answers=${afterAsk.answers}, requests=${questionRequests.length}`)

// 7. 三态样式已加载（推断虚框 + 未知中性色）
const groundingClasses = await run(`(() => {
  const names = ['evidence', 'inference', 'unknown']
  const css = [...document.styleSheets].flatMap((s) => { try { return [...s.cssRules] } catch { return [] } })
    .map((r) => r.cssText).join('\\n')
  return names.every((n) => css.includes('.grounding-' + n))
})()`)
check('三种 grounding 样式已进入页面', groundingClasses === true, `loaded=${groundingClasses}`)

await cdp.send('Target.closeTarget', { targetId })
cdp.close()
const failed = results.filter((r) => !r.pass).length
console.log(`\n${results.length - failed}/${results.length} PASS`)
process.exit(failed ? 1 : 0)
