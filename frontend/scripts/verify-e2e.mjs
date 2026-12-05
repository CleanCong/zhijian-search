// 端到端 + 埋点验证：真实浏览器提交问题，检查六类事件是否真的落到后端
// 用法：node scripts/verify-e2e.mjs <邀请码> [host]
// 前置：Chrome/Edge 开 CDP（127.0.0.1:9222，需 --ignore-certificate-errors）
//
// 为什么要走真实浏览器：
// B 的单测证明「调用 track() 会发出请求」，但证明不了组件里真的调用了 track()。
// 只有点一次页面、再看后端计数涨没涨，才能证明接线是通的。

import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

// 自签证书：Node 的 fetch 默认拒绝，这里只对本验证脚本关闭校验
process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0'

const CODE = process.argv[2] || ''
const HOST = process.argv[3] || '47.238.165.6'
const BASE = `https://${HOST}`
const QUESTION = '为什么天空是蓝色'

// 传 task_id 时直接打开历史任务（用于验证带争议的包），不提交新问题
const TASK_ID = process.argv[4] || ''

if (!CODE) {
  console.error('用法：node scripts/verify-e2e.mjs <邀请码> [host]')
  process.exit(2)
}

const results = []
const check = (name, pass, detail = '') => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

const summary = async () => {
  const r = await fetch(`${BASE}/api/v1/events/summary?invite=${CODE}&days=7&limit=20`)
  const body = await r.json()
  return body.data
}

const before = await summary()
console.log(`基线事件总数 ${before.total}：${JSON.stringify(before.by_event)}`)

const version = await (await fetch('http://127.0.0.1:9222/json/version')).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)

const errs = []
cdp.on('Runtime.exceptionThrown', (p) => errs.push(p.exceptionDetails?.text || 'exception'))

const { sessionId } = await newPage(
  cdp,
  `${BASE}/app/?invite=${CODE}` + (TASK_ID ? `&task_id=${TASK_ID}` : ''),
)
await waitReady(cdp, sessionId)
await sleep(2500)

if (TASK_ID) {
  // 历史任务：等页面加载出讲解，不重新提交
  for (let i = 0; i < 20; i++) {
    const flag = await evaluate(cdp, sessionId, `document.querySelector('.live-flag')?.innerText || ''`)
    if (flag) { console.log(`     载入历史任务：${flag}`); break }
    await sleep(1000)
  }
}

// React 受控 input：必须用原生 setter + input 事件，直接改 value 不会触发 onChange
if (!TASK_ID) await evaluate(cdp, sessionId, `(() => {
  const el = document.querySelector('.ask-input')
  if (!el) return 'NO_INPUT'
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  setter.call(el, ${JSON.stringify(QUESTION)})
  el.dispatchEvent(new Event('input', { bubbles: true }))
  return el.value
})()`)

await sleep(400)
if (!TASK_ID) {
  const beforeSubmit = await evaluate(cdp, sessionId, `({
    disabled: document.querySelector('.ask-button')?.disabled,
    value: document.querySelector('.ask-input')?.value,
  })`)
  check('问题已填入输入框', beforeSubmit.value === QUESTION, JSON.stringify(beforeSubmit))

  await evaluate(cdp, sessionId, `(() => {
    const btn = document.querySelector('.ask-button')
    if (!btn) return 'NO_BUTTON'
    btn.click()
    return 'clicked'
  })()`)
}

// 等真实生成（约 20s，留足余量），期间观察阶段文本变化
let stage = ''
let done = false
if (TASK_ID) {
  done = true
} else {
  for (let i = 0; i < 60; i++) {
    await sleep(2000)
    const s = await evaluate(cdp, sessionId, `({
      stage: document.querySelector('.ask-status')?.innerText || '',
      flag: document.querySelector('.live-flag')?.innerText || '',
      err: document.querySelector('.ask-error')?.innerText || '',
      bodyLen: document.body.innerText.length,
    })`)
    if (s.stage && s.stage !== stage) {
      stage = s.stage
      console.log(`     阶段：${stage}`)
    }
    if (s.flag) {
      console.log(`     完成：${s.flag}`)
      done = true
      break
    }
    if (s.err) {
      console.log(`     错误：${s.err.slice(0, 80)}`)
      break
    }
  }
}
check('讲解已在页面渲染', done, done ? '' : '超时或失败')

// explanation_opened 只在「暂停 → 播放」时记一次，不点播放不会触发
if (done) {
  await evaluate(cdp, sessionId, `(() => {
    const btn = document.querySelector('.play-button')
    if (!btn) return 'NO_PLAY'
    btn.click()
    return 'clicked'
  })()`)
  await sleep(1200)
}

// 展开争议观点：controversy_expanded 只在点「看这一方的依据」时记
const controversy = await evaluate(cdp, sessionId, `(() => {
  const btns = [...document.querySelectorAll('.viewpoint-toggle')]
  if (!btns.length) return 'NO_VIEWPOINT'
  btns[0].click()
  return 'clicked'
})()`)
if (controversy === 'clicked') await sleep(1500)
console.log(`     争议观点：${controversy}`)

// 反馈：FeedbackPanel 是 <details>，先展开再填再提交
const feedback = await evaluate(cdp, sessionId, `(() => {
  const block = document.querySelector('.feedback-block')
  if (!block) return 'NO_FEEDBACK'
  block.open = true
  const el = block.querySelector('textarea')
  if (!el) return 'NO_TEXTAREA'
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set
  setter.call(el, '证据展示很清楚，但希望来源能直接标注可信度。')
  el.dispatchEvent(new Event('input', { bubbles: true }))
  const btn = block.querySelector('.feedback-submit')
  if (!btn) return 'NO_SUBMIT'
  btn.click()
  return 'clicked'
})()`)
if (feedback === 'clicked') await sleep(1500)
console.log(`     反馈入口：${feedback}`)

// 追问：包内提问，会再走一次生成链路
const followup = await evaluate(cdp, sessionId, `(() => {
  const el = document.querySelector('input[aria-label="输入追问"]')
  if (!el) return 'NO_INPUT'
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  setter.call(el, '瑞利散射强度随波长怎么变化？')
  el.dispatchEvent(new Event('input', { bubbles: true }))
  const form = el.closest('form')
  if (!form) return 'NO_FORM'
  form.requestSubmit ? form.requestSubmit() : form.querySelector('button')?.click()
  return 'clicked'
})()`)
if (followup === 'clicked') {
  // 追问成功后答案替换讲解区，.question-note 只在「无法回答」时出现，
  // 所以这里等按钮从「提问中…」恢复，而不是等提示文案（上一版即因此误判超时）
  for (let i = 0; i < 40; i++) {
    await sleep(1000)
    const state = await evaluate(cdp, sessionId, `(() => {
      const form = document.querySelector('input[aria-label="输入追问"]')?.closest('form')
      const btn = form?.querySelector('button')
      return { label: btn?.innerText || '', note: document.querySelector('.question-note')?.innerText || '' }
    })()`)
    if (state.label && state.label !== '提问中…') {
      console.log(`     追问完成：按钮=${state.label}${state.note ? ' · ' + state.note.slice(0, 40) : ''}`)
      break
    }
  }
}
console.log(`     追问入口：${followup}`)

await sleep(2500)
const after = await summary()
const delta = {}
for (const [k, v] of Object.entries(after.by_event)) {
  const old = before.by_event[k] || 0
  if (v > old) delta[k] = v - old
}
console.log(`事件增量：${JSON.stringify(delta)}`)

if (!TASK_ID) check('question_submitted 已上报', (delta.question_submitted || 0) >= 1)
check('explanation_opened 已上报', (delta.explanation_opened || 0) >= 1)
if (controversy === 'clicked') {
  check('controversy_expanded 已上报', (delta.controversy_expanded || 0) >= 1)
}
if (feedback === 'clicked') {
  check('feedback_submitted 已上报', (delta.feedback_submitted || 0) >= 1)
}
if (followup === 'clicked') {
  check('followup_submitted 已上报', (delta.followup_submitted || 0) >= 1)
}
check('页面无 JS 异常', errs.length === 0, errs.slice(0, 2).join(' | '))

const failed = results.filter((r) => !r.pass)
console.log(`\n结果：${results.length - failed.length}/${results.length} 通过`)
process.exit(failed.length ? 1 : 0)
