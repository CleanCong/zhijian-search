import { useState } from 'react'
import { sourceTypeOf, track } from '../../analytics/events'
import type { Claim, ClaimEvidence, Evidence } from '../../types/package'
import type { TraceBudget } from '../../types/trace'
import {
  COMPLETENESS_DETAIL,
  COMPLETENESS_LABEL,
  completenessTagFor,
  showsEvidenceStatus,
} from './completeness'
import {
  CONFIDENCE_LABEL,
  STATUS_LABEL,
  collapseReason,
  getClaimEvidence,
  sourceLine,
} from './utils'

interface Props {
  claim: Claim
  allEvidence: Evidence[]
  allLinks: ClaimEvidence[]
  isConsensus: boolean
  /** 低可信主张默认折叠，但整条始终留在列表里，可展开查看。 */
  defaultCollapsed?: boolean
  /** B-Q1：来自 GET /trace 的预算快照；真实任务拿不到时为 null，不渲染完整性标注。 */
  budget?: TraceBudget | null
}

export default function ClaimCard({
  claim,
  allEvidence,
  allLinks,
  isConsensus,
  defaultCollapsed = false,
  budget,
}: Props) {
  const [expanded, setExpanded] = useState(!defaultCollapsed)
  const [sourcesOpen, setSourcesOpen] = useState(false)
  const sources = getClaimEvidence(claim, allEvidence, allLinks)

  /** 只记「主动展开来源」这一个动作，收起不记；首屏已展开的不算用户查看。 */
  const toggleSources = () => {
    if (!sourcesOpen && sources.length > 0) {
      const primary = sources[0].item
      track('source_viewed', {
        source_type: sourceTypeOf(primary.url),
        evidence_id: primary.evidence_id,
        source_count: sources.length,
        claim_id: claim.claim_id,
      })
    }
    setSourcesOpen((v) => !v)
  }

  // 分析完整性是独立维度：不重算 evidence_status，只决定标签显隐与附加说明。
  // 真实任务 Trace 失败时 budget 为 null → 不显示任何完整性标注，也不回退 demo。
  const completeness = completenessTagFor(claim.claim_id, budget)
  const showStatus = showsEvidenceStatus(completeness)
  const statusTag = showStatus && (
    <span className="status-label">{STATUS_LABEL[claim.evidence_status]}</span>
  )
  const incompleteTag = completeness !== null && completeness !== 'complete' && (
    <>
      <span className={`completeness-tag completeness-${completeness}`}>
        {COMPLETENESS_LABEL[completeness]}
      </span>
      <span className="completeness-detail">{COMPLETENESS_DETAIL[completeness]}</span>
    </>
  )

  return (
    <article className={`claim-card${defaultCollapsed ? ' claim-card-weak' : ''}`}>
      <div className="claim-head">
        <p className="claim-text">{claim.claim_text}</p>
        <span className={`badge badge-${claim.display_confidence}`}>
          {CONFIDENCE_LABEL[claim.display_confidence]}
        </span>
      </div>

      {!expanded ? (
        <>
          <div className="claim-meta">
            {statusTag}
            {incompleteTag}
            <span className="weak-tag">支撑较弱 · 已收起</span>
          </div>
          <p className="collapse-reason">收起原因：{collapseReason(claim)}</p>
          <button
            type="button"
            className="source-toggle"
            onClick={() => setExpanded(true)}
            aria-expanded={false}
          >
            展开查看依据
            <span className="chevron" aria-hidden="true" />
          </button>
        </>
      ) : (
        <>
          <div className="claim-meta">
            {statusTag}
            {incompleteTag}
            {isConsensus && <span className="consensus-tag">共识</span>}
            {claim.scope && <span>适用范围：{claim.scope}</span>}
            {claim.controversy && <span className="dispute-tag">存在不同说法</span>}
          </div>

          <button
            type="button"
            className="source-toggle"
            onClick={toggleSources}
            aria-expanded={sourcesOpen}
          >
            {sourcesOpen ? '收起来源' : `查看来源（${sources.length}）`}
            <span className={`chevron${sourcesOpen ? ' is-open' : ''}`} aria-hidden="true" />
          </button>

          {sourcesOpen && (
            <ul className="source-list">
              {sources.map(({ item, kind, label, quote }) => (
                <li key={item.evidence_id} className="source-item">
                  <div className="source-title">
                    <span className={`relation relation-${kind}`}>
                      {label}
                    </span>
                    {item.url ? (
                      // 纯跳转查看原始来源；不触发新检索、不创建新任务。
                      <a href={item.url} target="_blank" rel="noreferrer">
                        {item.title}
                      </a>
                    ) : (
                      <span>{item.title}</span>
                    )}
                  </div>
                  {quote && <p className="source-quote">「{quote}」</p>}
                  {item.content && (
                    <details className="source-raw">
                      <summary>查看原文</summary>
                      <p>{item.content}</p>
                    </details>
                  )}
                  <p className="source-line">{sourceLine(item)}</p>
                </li>
              ))}
            </ul>
          )}

          {defaultCollapsed && (
            <button
              type="button"
              className="source-toggle"
              onClick={() => {
                setExpanded(false)
                setSourcesOpen(false)
              }}
              aria-expanded
            >
              收起这条说法
              <span className="chevron is-open" aria-hidden="true" />
            </button>
          )}
        </>
      )}
    </article>
  )
}
