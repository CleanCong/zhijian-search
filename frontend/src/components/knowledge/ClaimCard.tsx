import { useState } from 'react'
import type { Claim, ClaimEvidence, Evidence } from '../../types/package'
import {
  CONFIDENCE_LABEL,
  RELATION_LABEL,
  getClaimEvidence,
  sourceLine,
} from './utils'

interface Props {
  claim: Claim
  allEvidence: Evidence[]
  allLinks: ClaimEvidence[]
  isConsensus: boolean
}

export default function ClaimCard({ claim, allEvidence, allLinks, isConsensus }: Props) {
  const [open, setOpen] = useState(false)
  const sources = getClaimEvidence(claim, allEvidence, allLinks)

  return (
    <article className="claim-card">
      <div className="claim-head">
        <p className="claim-text">{claim.claim_text}</p>
        <span className={`badge badge-${claim.display_confidence}`}>
          {CONFIDENCE_LABEL[claim.display_confidence]}
        </span>
      </div>

      <div className="claim-meta">
        {isConsensus && <span className="consensus-tag">共识</span>}
        {claim.scope && <span>适用范围：{claim.scope}</span>}
        {claim.controversy && <span className="dispute-tag">存在不同说法</span>}
      </div>

      <button type="button" className="source-toggle" onClick={() => setOpen((v) => !v)}>
        {open ? '收起来源' : `查看来源（${sources.length}）`}
        <span className={`chevron${open ? ' is-open' : ''}`} aria-hidden="true" />
      </button>

      {open && (
        <ul className="source-list">
          {sources.map(({ item, relation, quote }) => (
            <li key={item.evidence_id} className="source-item">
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
            </li>
          ))}
        </ul>
      )}
    </article>
  )
}
