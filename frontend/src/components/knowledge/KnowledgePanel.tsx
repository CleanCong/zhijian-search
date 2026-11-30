import packageData from '../../mock/package.json'
import type { KnowledgePackage } from '../../types/package'
import ClaimCard from './ClaimCard'
import ControversyPanel from './ControversyPanel'
import QuestionPanel from './QuestionPanel'

const data = packageData as unknown as KnowledgePackage

export default function KnowledgePanel() {
  const consensusIds = new Set(data.consensus)

  // 低可信主张不放进主要说法，它会在争议卡片里以「已收起」形态出现
  const mainClaims = data.claims.filter((claim) => claim.display_confidence !== 'low')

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

      {/* 观点卡：每条带证据状态与可展开来源 */}
      <section className="claims-block">
        <div className="section-head">
          <h2>主要说法</h2>
          <span className="section-hint">点开可看每条依据谁的说法</span>
        </div>
        <div className="claims-list">
          {mainClaims.map((claim) => (
            <ClaimCard
              key={claim.claim_id}
              claim={claim}
              allEvidence={data.evidence}
              allLinks={data.claim_evidences}
              isConsensus={consensusIds.has(claim.claim_id)}
            />
          ))}
        </div>
      </section>

      {/* 争议：双方观点全保留，低可信一方在卡片内收起可展开 */}
      {data.controversies.length > 0 && (
        <ControversyPanel
          controversy={data.controversies[0]}
          claims={data.claims}
          allEvidence={data.evidence}
          allLinks={data.claim_evidences}
        />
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
