import { useState } from 'react'
import type { Analogy, Claim } from '../../types/package'

/**
 * 类比展示。类比最容易误导人，所以 limitations 必须和解释一起出现，
 * 不能只展示「像什么」而藏起「哪里不像」。内容全部来自包内字段。
 */
export default function AnalogyPanel({
  analogy,
  claims,
}: {
  analogy: Analogy
  claims: Claim[]
}) {
  const [open, setOpen] = useState(false)
  const claimById = new Map(claims.map((claim) => [claim.claim_id, claim]))
  const related = analogy.related_claim_ids
    .map((id) => claimById.get(id))
    .filter((claim): claim is Claim => Boolean(claim))

  return (
    <section className="mini-block analogy-block">
      <div className="section-head">
        <h2>打个比方</h2>
        <span className="section-hint">帮助理解，但不等于原文结论</span>
      </div>
      <div className="analogy-card">
        <button
          type="button"
          className="analogy-toggle"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
        >
          {analogy.title || '生活类比'}
          <span className={`chevron${open ? ' is-open' : ''}`} aria-hidden="true" />
        </button>

        {open && (
          <div className="analogy-detail">
            {analogy.explanation && <p className="analogy-explanation">{analogy.explanation}</p>}

            {analogy.mappings.length > 0 && (
              <ul className="analogy-mappings">
                {analogy.mappings.map((mapping, index) => (
                  <li key={index}>
                    <span>{mapping.from}</span>
                    <span aria-hidden="true">→</span>
                    <span>{mapping.to}</span>
                  </li>
                ))}
              </ul>
            )}

            <div className="analogy-limitations">
              <strong>这个类比在哪里不成立</strong>
              {analogy.limitations.length > 0 ? (
                <ul>
                  {analogy.limitations.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p>当前知识包没有给出类比边界，请谨慎使用这个类比。</p>
              )}
            </div>

            {related.length > 0 && (
              <div className="analogy-related">
                <p className="glossary-caption">对应的说法：</p>
                <ul className="glossary-claims">
                  {related.map((claim) => (
                    <li key={claim.claim_id}>{claim.claim_text}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
