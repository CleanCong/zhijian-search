import { useState } from 'react'
import type {
  Claim,
  ClaimEvidence,
  Controversy,
  Evidence,
} from '../../types/package'
import {
  CONFIDENCE_LABEL,
  RELATION_LABEL,
  collapseReason,
  getClaimEvidence,
  sourceLine,
} from './utils'

interface Props {
  controversy: Controversy
  claims: Claim[]
  allEvidence: Evidence[]
  allLinks: ClaimEvidence[]
}

export default function ControversyPanel({
  controversy,
  claims,
  allEvidence,
  allLinks,
}: Props) {
  const [openIndex, setOpenIndex] = useState<number | null>(null)

  const claimById = new Map(claims.map((claim) => [claim.claim_id, claim]))

  // 争议里的观点全部保留，不抹平任何一方。
  // 引用了低可信主张的一方默认收起，点开可看原因与来源。
  const isWeakView = (viewClaimIds: string[]) =>
    viewClaimIds.some((id) => claimById.get(id)?.display_confidence === 'low')

  return (
    <section className="controversy-block">
      <div className="section-head">
        <h2>存在分歧的说法</h2>
        <span className="section-hint">不同说法都被保留，判断权在你</span>
      </div>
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
                    {viewClaims.map((claim) => (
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
                        {getClaimEvidence(claim, allEvidence, allLinks).map(
                          ({ item, relation, quote }) => (
                            <div key={item.evidence_id} className="source-item">
                              <div className="source-title">
                                <span className={`relation relation-${relation}`}>
                                  {RELATION_LABEL[relation]}
                                </span>
                                <a href={item.url} target="_blank" rel="noreferrer">
                                  {item.title}
                                </a>
                              </div>
                              {quote && <p className="source-quote">「{quote}」</p>}
                              <p className="source-line">{sourceLine(item)}</p>
                            </div>
                          ),
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </section>
  )
}
