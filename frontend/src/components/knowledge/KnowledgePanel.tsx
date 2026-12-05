import { useEffect, useMemo, useState } from 'react'
import { getTraceBudget } from '../../api/generation'
import { health } from '../../api/knowledge'
import packageData from '../../mock/package.json'
import packageDisplayData from '../../mock/package-display.json'
import traceData from '../../mock/trace.json'
import { normalizePackage } from '../../types/package'
import { normalizeBudget, type TraceBudget } from '../../types/trace'
import AnalogyPanel from './AnalogyPanel'
import ClaimCard from './ClaimCard'
import ControversyPanel from './ControversyPanel'
import FeedbackPanel from './FeedbackPanel'
import GlossaryList from './GlossaryList'
import QuestionPanel, { type QuestionPrefill } from './QuestionPanel'
import {
  effectiveBudget,
  traceNotice,
  type TraceState,
} from './completeness'
import { allControversies, displayClaims } from './utils'

// ?demo=display 切换到覆盖四状态/双争议/孤儿低可信的展示样例，供 B2-2 验收截图。
// 默认仍是原 Mock，不影响日常演示。
const demoMode = typeof window !== 'undefined'
  && new URLSearchParams(window.location.search).get('demo') === 'display'
// 没有真实包时用的演示数据
const demoPackage = demoMode ? packageDisplayData : packageData
// 演示模式用随包附带的 trace 快照；接上真实任务后由 GET /trace 覆盖。
const demoBudget = normalizeBudget(traceData.budget)

function readTaskId(): string {
  if (typeof window === 'undefined') return ''
  const params = new URLSearchParams(window.location.search)
  return params.get('task_id') ?? ''
}

export default function KnowledgePanel({
  package: realPackage,
  taskId: realTaskId,
}: {
  /** 真实任务的知识包。不传则用演示数据 */
  package?: unknown
  /** 真实任务 ID，用于拉 Trace。不传则读 URL 参数 */
  taskId?: string
} = {}) {
  const taskId = realTaskId ?? readTaskId()
  // 真实包优先；没有就用演示数据。useMemo 避免每次渲染重建
  const data = useMemo(
    () => normalizePackage(realPackage ?? demoPackage),
    [realPackage],
  )
  const [traceState, setTraceState] = useState<TraceState>(
    taskId ? 'loading' : 'demo',
  )
  const [fetchedBudget, setFetchedBudget] = useState<TraceBudget | null>(null)
  // M3 功能开关：默认 false，拿不到 health 或字段缺失时都不主动调用追问 API。
  const [dialogueEnabled, setDialogueEnabled] = useState(false)
  // 关联问题点击 → 预填当前包内追问，同时滚动到追问区。
  const [prefill, setPrefill] = useState<QuestionPrefill | null>(null)
  // 有真实 task_id 时绝不回退 demoBudget：拿不到就是「暂不可用」。
  const budget = effectiveBudget(traceState, fetchedBudget, demoBudget)

  useEffect(() => {
    let alive = true
    health()
      .then((data) => {
        if (alive) setDialogueEnabled(data.features?.dialogue === true)
      })
      .catch(() => {
        // 健康检查失败保持关闭：宁可不用追问，也不能误调用后端。
        if (alive) setDialogueEnabled(false)
      })
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    if (!taskId) {
      setTraceState('demo')
      setFetchedBudget(null)
      return
    }
    let alive = true
    setTraceState('loading')
    setFetchedBudget(null)
    getTraceBudget(taskId)
      .then((result) => {
        if (!alive) return
        setFetchedBudget(result)
        setTraceState('ready')
      })
      .catch(() => {
        if (!alive) return
        // 真实任务 Trace 失败：清空预算，展示「暂不可用」，不臆造完整性。
        setFetchedBudget(null)
        setTraceState('unavailable')
      })
    return () => {
      alive = false
    }
  }, [taskId])

  const consensusIds = new Set(data.consensus)
  const claims = displayClaims(data)
  const controversies = allControversies(data)
  const notice = traceNotice(traceState, budget)

  return (
    <div className="knowledge">
      {/* 大字结论：第一屏可见 */}
      <section className="conclusion-block">
        <span className="section-kicker">结论</span>
        <p className="conclusion-text">{data.query}</p>
        <p className="conclusion-sub">
          以下判断基于 {data.claims.length} 条主张、{data.evidence.length} 条来源，
          其中 {data.controversies.length} 处存在分歧。
        </p>
        {notice && (
          <p
            className={`budget-summary${traceState === 'unavailable' ? ' budget-unavailable' : ''}`}
          >
            {notice}
          </p>
        )}
      </section>

      {/* 术语前置：点开术语可看定义对应的包内说法（M3-3） */}
      {data.glossary.length > 0 && (
        <section className="mini-block">
          <div className="section-head">
            <h2>先懂这几个词</h2>
            <span className="section-hint">点术语看对应的说法</span>
          </div>
          <GlossaryList items={data.glossary} claims={data.claims} />
        </section>
      )}

      {/* 类比：必须连同「哪里不成立」一起展示 */}
      {data.analogy.title && (
        <AnalogyPanel analogy={data.analogy} claims={data.claims} />
      )}

      {/* 观点卡：全部主张都在；低可信只折叠，不删除 */}
      <section className="claims-block">
        <div className="section-head">
          <h2>全部说法</h2>
          <span className="section-hint">含支撑较弱的主张，点开可查看</span>
        </div>
        <div className="claims-list">
          {claims.map(({ claim, collapsed }) => (
            <ClaimCard
              key={claim.claim_id}
              claim={claim}
              allEvidence={data.evidence}
              allLinks={data.claim_evidences}
              isConsensus={consensusIds.has(claim.claim_id)}
              defaultCollapsed={collapsed}
              budget={budget}
            />
          ))}
        </div>
      </section>

      {/* 争议：全部争议都展示，双方观点保留，低可信一方在卡片内收起可展开 */}
      {controversies.length > 0 && (
        <section className="controversy-block">
          <div className="section-head">
            <h2>存在分歧的说法</h2>
            <span className="section-hint">不同说法都被保留，判断权在你</span>
          </div>
          {controversies.map((controversy) => (
            <ControversyPanel
              key={controversy.controversy_id}
              controversy={controversy}
              claims={data.claims}
              allEvidence={data.evidence}
              allLinks={data.claim_evidences}
              budget={budget}
            />
          ))}
        </section>
      )}

      {/* 未解问题 */}
      {data.unresolved_questions.length > 0 && (
        <section className="mini-block">
          <div className="section-head">
            <h2>还没有定论的部分</h2>
          </div>
          <ul className="plain-list">
            {data.unresolved_questions.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </section>
      )}

      <QuestionPanel
        packageId={data.package_id}
        evidence={data.evidence}
        claims={data.claims}
        enabled={dialogueEnabled}
        prefill={prefill}
      />

      {/* 关联问题：点击进入当前包内追问并预填；有 url 时另给「查看原问题」纯跳转 */}
      {data.related_questions.length > 0 && (
        <section className="mini-block">
          <div className="section-head">
            <h2>可以继续问</h2>
            <span className="section-hint">在当前知识包内追问</span>
          </div>
          <ul className="related-list">
            {data.related_questions.map((item) => (
              <li key={item.question_id}>
                <button
                  type="button"
                  className="related-ask"
                  onClick={() =>
                    setPrefill({ question: item.question, nonce: Date.now() + Math.random() })
                  }
                >
                  {item.question}
                  <span aria-hidden="true">→</span>
                </button>
                <span className="related-reason">{item.reason}</span>
                {item.url && (
                  <a
                    className="related-source"
                    href={item.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    查看原问题
                  </a>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* 反馈入口：当前包内提交，只走 feedback_submitted 事件 */}
      <FeedbackPanel />
    </div>
  )
}
