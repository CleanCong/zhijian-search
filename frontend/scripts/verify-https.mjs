// H4 验证：自签 HTTPS + 邀请码在真实浏览器下的可用性
// 用法：node scripts/verify-https.mjs <邀请码> [host]
// 前置：本机已启动 Chrome/Edge 并开启 CDP（默认 127.0.0.1:9222，需 --ignore-certificate-errors）
import { CDP, newPage, evaluate, waitReady, sleep } from './cdp.mjs'

const CODE = process.argv[2] || ''
const HOST = process.argv[3] || '47.238.165.6'
const BASE = `https://${HOST}`
const AUDIO = '/media/audio/tts_10e77f8d338781ec.mp3'

if (!CODE) {
  console.error('用法：node scripts/verify-https.mjs <邀请码> [host]')
  process.exit(2)
}

const results = []
const check = (name, pass, detail = '') => {
  results.push({ name, pass })
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

const version = await (await fetch('http://127.0.0.1:9222/json/version')).json()
const cdp = await CDP.connect(version.webSocketDebuggerUrl)

const errs = []
cdp.on('Runtime.exceptionThrown', (p) => errs.push(p.exceptionDetails?.text || 'exception'))

// 1. 无邀请码：应被拦
{
  const { sessionId } = await newPage(cdp, `${BASE}/app/`)
  await sleep(1800)
  const r = await evaluate(cdp, sessionId, `({ text: document.body.innerText.slice(0, 160), title: document.title })`)
  check('未授权访问被拦（401 提示页）', r.text.includes('需要邀请码'), `title=${r.title}`)
}

// 2. 带邀请码：正常渲染
const { sessionId } = await newPage(cdp, `${BASE}/app/?invite=${CODE}`)
await waitReady(cdp, sessionId)
await sleep(3500)
await cdp.send('Network.enable', {}, sessionId)

const dom = await evaluate(cdp, sessionId, `({
  title: document.title,
  rootChildren: document.querySelector('#root')?.children.length ?? -1,
  textLen: document.body.innerText.length,
  blocked: document.body.innerText.includes('需要邀请码')
})`)
check('带邀请码页面正常渲染', dom.rootChildren > 0 && !dom.blocked,
  `rootChildren=${dom.rootChildren}, textLen=${dom.textLen}, title=${dom.title}`)
check('页面无 JS 异常', errs.length === 0, errs.join('; '))

// 3. cookie 已种且 HttpOnly
const { cookies } = await cdp.send('Network.getCookies', { urls: [BASE] }, sessionId)
const ck = cookies.find((c) => c.name === 'zj_invite')
check('邀请码 cookie 已种（HttpOnly）', !!ck && ck.httpOnly === true,
  ck ? `httpOnly=${ck.httpOnly}, secure=${ck.secure}, expires=${new Date(ck.expires * 1000).toISOString().slice(0, 10)}` : 'missing')

// 4. 页面内 API 走 HTTPS
const api = await evaluate(cdp, sessionId,
  `fetch('/api/v1/health').then(r => ({ code: r.status })).catch(e => ({ code: -1, err: String(e) }))`)
check('页面内 API 经 HTTPS 返回 200', api.code === 200, `code=${api.code}`)

// 5. 不带参数、仅靠 cookie 再次访问
{
  const { sessionId: s2 } = await newPage(cdp, `${BASE}/app/`)
  await waitReady(cdp, s2)
  await sleep(2500)
  const r = await evaluate(cdp, s2,
    `({ blocked: document.body.innerText.includes('需要邀请码'), rootChildren: document.querySelector('#root')?.children.length ?? -1 })`)
  check('仅凭 cookie 再次访问成功', !r.blocked && r.rootChildren > 0, `rootChildren=${r.rootChildren}`)
}

// 6. 音频 Range 走 HTTPS
const audio = await evaluate(cdp, sessionId,
  `fetch('${AUDIO}', { headers: { Range: 'bytes=0-1023' } })
     .then(r => ({ code: r.status, len: r.headers.get('content-length') }))
     .catch(e => ({ code: -1, err: String(e) }))`)
check('HTTPS 音频 Range 可读（206）', audio.code === 206, `code=${audio.code}, len=${audio.len}`)

// 7. 历史任务页仍可用
{
  const { sessionId: s3 } = await newPage(cdp, `${BASE}/app/?invite=${CODE}&task_id=task_306b114b`)
  await waitReady(cdp, s3)
  await sleep(4500)
  const r = await evaluate(cdp, s3,
    `({ textLen: document.body.innerText.length, blocked: document.body.innerText.includes('需要邀请码') })`)
  check('历史任务页 HTTPS 可打开', !r.blocked && r.textLen > 200, `textLen=${r.textLen}`)
}

const pass = results.filter((r) => r.pass).length
const fail = results.length - pass
console.log(`===== PASS=${pass} FAIL=${fail} =====`)
process.exit(fail ? 1 : 0)
