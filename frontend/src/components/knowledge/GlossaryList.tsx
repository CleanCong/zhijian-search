import { useState } from 'react'
import type { Claim, GlossaryItem } from '../../types/package'

/**
 * 术语列表：定义来自包内 GlossaryItem，关联说法按 related_claim_ids 从当前包内查表。
 * 这里不生成解释、不检索外部资料；ID 不存在就不展示关联说法。
 */
export default function GlossaryList({
  items,
  claims,
}: {
  items: GlossaryItem[]
  claims: Claim[]
}) {
  const [openIndex, setOpenIndex] = useState<number | null>(null)
  const claimById = new Map(claims.map((claim) => [claim.claim_id, claim]))

  return (
    <dl className="glossary-list">
      {items.map((item, index) => {
        const open = openIndex === index
        const related = item.related_claim_ids
          .map((id) => claimById.get(id))
          .filter((claim): claim is Claim => Boolean(claim))

        return (
          <div key={`${item.term}-${index}`} className="glossary-item">
            <dt>
              <button
                type="button"
                className="glossary-term"
                onClick={() => setOpenIndex(open ? null : index)}
                aria-expanded={open}
              >
                {item.term}
                <span className={`chevron${open ? ' is-open' : ''}`} aria-hidden="true" />
              </button>
            </dt>
            <dd>
              <p className="glossary-definition">{item.definition}</p>
              {open && (
                <div className="glossary-detail">
                  {related.length > 0 ? (
                    <>
                      <p className="glossary-caption">这个词出现在以下说法里：</p>
                      <ul className="glossary-claims">
                        {related.map((claim) => (
                          <li key={claim.claim_id}>{claim.claim_text}</li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <p className="glossary-caption">当前知识包没有关联到具体说法。</p>
                  )}
                </div>
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}
