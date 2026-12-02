import { useState } from 'react'
import type {
  Claim,
  ClaimEvidence,
  Controversy,
  Evidence,
} from '../../types/package'
import type { TraceBudget } from '../../types/trace'
import {
  COMPLETENESS_DETAIL,
  COMPLETENESS_LABEL,
  completenessTagFor,
} from './completeness'
import {
  CONFIDENCE_LABEL,
  collapseReason,
  getClaimEvidence,
  sourceLine,
} from './utils'

interface Props {
  controversy: Controversy
  claims: Claim[]
  allEvidence: Evidence[]
  allLinks: ClaimEvidence[]
  /** B-Q1：争议里的主张也要标注分析完整性；null 时不标注（Trace 暂不可用）。 */
  budget?: TraceBudget | null
}

/** 单个争议的卡片；外层 section 由 KnowledgePanel 统一渲染，便于展示全部争议。 */
export default function ControversyPanel({
  controversy,
  claims,
  allEvidence,
  allLinks,
  budget,
}: Props) {
  const [openIndex, setOpenIndex] = useState<number | null>(null)

  const claimById = new Map(claims.map((claim) => [claim.claim_id, claim]))

  // 争议里的观点全部保留，不抹平任何一方。
  // 引用了低可信主张的一方默认收起，点开可看原因与来源。
  const isWeakView = (viewClaimIds: string[]) =>
    viewClaimIds.some((id) => claimById.get(id)?.display_confidence === 'low')

  return (
    <div className="controversy-card">
      <h3>{controversy.title}</h3>
      <p className="controversy-desc">{controversy.description}</p>
      <div className="viewpoints">
        {controversy.viewpoints.map((view, index) => {
          const weak = isWeakView(view.claim_ids)
          const expanded = openIndex === index
          const viewClaims = view.claim_ids
            .map((id) => claimById.get(id))
            .filter((claim): claim is Claim => Boolean(claim))

          return (
            <div key={index} className={`viewpoint${weak ? ' viewpoint-weak' : ''}`}>
              <div className="viewpoint-head">
                <span className="viewpoint-index">观点 {index + 1}</span>
                {weak && <span className="weak-tag">支撑较弱 · 已收起</span>}
              </div>
              <p className="viewpoint-position">{view.position}</p>

              <button
                type="button"
                className="viewpoint-toggle"
                onClick={() => setOpenIndex(expanded ? null : index)}
                aria-expanded={expanded}
              >
                {expanded ? '收起细节' : weak ? '为什么被收起？点开看依据' : '看这一方的依据'}
                <span className={`chevron${expanded ? ' is-open' : ''}`} aria-hidden="true" />
              </button>

              {expanded && (
                <div className="viewpoint-detail">
                  {viewClaims.map((claim) => {
                    // Trace 暂不可用时不渲染任何完整性标注，也不回退 demo。
                    const completeness = completenessTagFor(claim.claim_id, budget)
                    return (
                      <div key={claim.claim_id} className="viewpoint-claim">
                        <p className="viewpoint-claim-text">
                          <span className={`badge badge-${claim.display_confidence}`}>
                            {CONFIDENCE_LABEL[claim.display_confidence]}
                          </span>
                          {claim.claim_text}
                        </p>
                        {weak && (
                          <p className="collapse-reason">
                            收起原因：{collapseReason(claim)}
                          </p>
                        )}
                        {completeness !== null && completeness !== 'complete' && (
                          <p className="completeness-line">
                            <span
                              className={`completeness-tag completeness-${completeness}`}
                            >
                              {COMPLETENESS_LABEL[completeness]}
                            </span>
                            {COMPLETENESS_DETAIL[completeness]}
                          </p>
                        )}
                        {getClaimEvidence(claim, allEvidence, allLinks).map(
                          ({ item, kind, label, quote }) => (
                            <div key={item.evidence_id} className="source-item">
                              <div className="source-title">
                                <span className={`relation relation-${kind}`}>
                                  {label}
                                </span>
                                <a href={item.url ?? undefined} target="_blank" rel="noreferrer">
                                  {item.title}
                                </a>
                              </div>
                              {quote && <p className="source-quote">「{quote}」</p>}
                              <p className="source-line">{sourceLine(item)}</p>
                            </div>
                          ),
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
