import type { Claim, Evidence } from '../../types/package'
import {
  INFERENCE_WARNING,
  UNKNOWN_NOTICE,
  presentationFor,
  resolveAnswerClaims,
  resolveAnswerEvidence,
  type AnswerDisplayData,
} from './grounding'
import { sourceLine } from './utils'

/**
 * 追问答案的展示组件。
 *
 * 严格只做展示：答案文本、grounding 分类、ID 都由后端传入，这里不生成、不判定、不补全。
 * 三种 grounding 用「标签 + 颜色 + 固定说明」三重区分：
 *   evidence   墨绿「有依据」   —— 可点开证据原文与来源
 *   inference  赭石「推断」     —— 固定警示语，材料只作相关参考
 *   unknown    中性「暂无依据」 —— 明说无法回答，不展示证据以免误导
 */
export default function AnswerView({
  data,
  evidence,
  claims,
}: {
  data: AnswerDisplayData
  evidence: Evidence[]
  claims: Claim[]
}) {
  const presentation = presentationFor(data.grounding)
  const kind = presentation.className
  const relatedEvidence = resolveAnswerEvidence(data.evidence_ids, evidence)
  const relatedClaims = resolveAnswerClaims(data.claim_ids, claims)
  // unknown 即使带了 ID 也不展示：不能让「相关材料」被读成「有依据的回答」。
  const showSources = kind !== 'unknown' && (relatedEvidence.length > 0 || relatedClaims.length > 0)

  return (
    <article className={`answer-view answer-${kind}`} data-grounding={kind}>
      <div className="answer-head">
        <span className={`grounding-badge grounding-${kind}`}>{presentation.label}</span>
        <span className="grounding-note">{presentation.note}</span>
      </div>

      {kind === 'inference' && (
        <p className="inference-warning" role="note">
          {INFERENCE_WARNING}
        </p>
      )}

      <p className="answer-text">{data.answer}</p>

      {kind === 'unknown' && (
        <p className="unknown-notice" role="note">
          {UNKNOWN_NOTICE}
        </p>
      )}

      {showSources && (
        <div className="answer-sources">
          {kind === 'inference' && (
            <p className="source-caption">以下材料与问题相关，仅供推断参考，并非原文结论：</p>
          )}
          {kind === 'evidence' && (
            <p className="source-caption">以下证据支持这个答案，可点开查看来源：</p>
          )}
          {relatedClaims.length > 0 && (
            <ul className="answer-claim-list">
              {relatedClaims.map((claim) => (
                <li key={claim.claim_id}>{claim.claim_text}</li>
              ))}
            </ul>
          )}
          {relatedEvidence.length > 0 && (
            <ul className="answer-evidence-list">
              {relatedEvidence.map(({ item, quote }) => (
                <li key={item.evidence_id}>
                  {item.url ? (
                    // 纯跳转查看原始来源；没有 onClick、不发请求，绝不触发新检索。
                    <a href={item.url} target="_blank" rel="noreferrer">
                      {item.title}
                    </a>
                  ) : (
                    <span>{item.title}</span>
                  )}
                  {quote && <p className="source-quote">「{quote}」</p>}
                  <p className="source-line">{sourceLine(item)}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {data.request_id && <p className="answer-request-id">请求编号：{data.request_id}</p>}
    </article>
  )
}
