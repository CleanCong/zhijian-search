import { useEffect, useMemo, useState } from 'react'
import { getTraceBudget } from '../../api/generation'
import packageData from '../../mock/package.json'
import packageDisplayData from '../../mock/package-display.json'
import traceData from '../../mock/trace.json'
import { normalizePackage } from '../../types/package'
import { normalizeBudget, type TraceBudget } from '../../types/trace'
import ClaimCard from './ClaimCard'
import ControversyPanel from './ControversyPanel'
import QuestionPanel from './QuestionPanel'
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
  // 有真实 task_id 时绝不回退 demoBudget：拿不到就是「暂不可用」。
  const budget = effectiveBudget(traceState, fetchedBudget, demoBudget)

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

      {/* 术语前置：先懂词，再看复杂说法 */}
      {data.glossary.length > 0 && (
        <section className="mini-block">
          <div className="section-head">
            <h2>先懂这几个词</h2>
            <span className="section-hint">后面的说法会用到</span>
          </div>
          <dl className="glossary-list">
            {data.glossary.map((item) => (
              <div key={item.term} className="glossary-item">
                <dt>{item.term}</dt>
                <dd>{item.definition}</dd>
              </div>
            ))}
          </dl>
        </section>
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

      <QuestionPanel />

      {/* 关联问题 */}
      {data.related_questions.length > 0 && (
        <section className="mini-block">
          <div className="section-head">
            <h2>可以继续问</h2>
          </div>
          <ul className="related-list">
            {data.related_questions.map((item) => (
              <li key={item.question_id}>
                {item.url ? (
                  <a href={item.url} target="_blank" rel="noreferrer">
                    {item.question}
                  </a>
                ) : (
                  <span>{item.question}</span>
                )}
                <span className="related-reason">{item.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
