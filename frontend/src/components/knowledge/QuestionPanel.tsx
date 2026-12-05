import { useEffect, useRef, useState } from 'react'
import { askQuestion, type AskAnswer } from '../../api/dialogue'
import { ApiError, isRetryable } from '../../api/client'
import { track } from '../../analytics/events'
import type { Claim, Evidence } from '../../types/package'
import AnswerView from './AnswerView'

/**
 * 追问入口。
 *
 * 边界：
 * - 答案文本与 grounding 全部来自后端，这里不生成、不拼接、不判定；
 * - health.features.dialogue 为 false 时**不调用追问 API**，只给出未开放提示；
 * - 关联问题预填当前包内追问，不创建新检索任务；
 * - 失败可重试，重复响应按序号丢弃，避免旧答案覆盖新问题。
 */
export interface QuestionPrefill {
  question: string
  /** 每次点击都变化，保证同一个问题再次点击也能重新预填并滚动到此区。 */
  nonce: number
}

interface Props {
  packageId: string
  evidence: Evidence[]
  claims: Claim[]
  enabled: boolean
  prefill?: QuestionPrefill | null
}

export default function QuestionPanel({
  packageId,
  evidence,
  claims,
  enabled,
  prefill,
}: Props) {
  const [value, setValue] = useState('')
  const [asked, setAsked] = useState('')
  const [answer, setAnswer] = useState<AskAnswer | null>(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [retryable, setRetryable] = useState(false)
  const [loading, setLoading] = useState(false)
  const sectionRef = useRef<HTMLElement | null>(null)
  const seqRef = useRef(0)

  useEffect(() => {
    if (!prefill?.question) return
    setValue(prefill.question)
    setAnswer(null)
    setNotice('')
    setError('')
    sectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [prefill])

  const run = async (raw: string) => {
    const question = raw.trim()
    if (!question || loading) return
    seqRef.current += 1
    const seq = seqRef.current
    setAsked(question)
    setAnswer(null)
    setNotice('')
    setError('')
    setRetryable(false)

    // 功能开关关闭时不发请求：M3-4 集成完成前 UI 不主动调用追问 API。
    if (!enabled) {
      setNotice('追问功能尚未开放，暂时不能回答。上面的知识仍可继续查看。')
      return
    }

    setLoading(true)
    try {
      const data = await askQuestion(packageId, question)
      if (seqRef.current !== seq) return
      if (data.placeholder) {
        // 后端过渡占位不是答案，不能当「有依据」的结论展示。
        setNotice('追问服务仍在接入中，暂时没有可用答案。')
      } else {
        // 成功拿到真实答案才记；未开放 / 失败 / 占位都不算一次追问完成。
        track('followup_submitted', {
          relation: data.grounding,
          in_package: data.claim_ids.length > 0,
          query_len: question.length,
        })
        setAnswer(data)
      }
    } catch (exc) {
      if (seqRef.current !== seq) return
      setError(exc instanceof ApiError ? exc.message : '追问失败，请稍后重试。')
      setRetryable(isRetryable(exc))
    } finally {
      if (seqRef.current === seq) setLoading(false)
    }
  }

  return (
    <section className="mini-block question-block" ref={sectionRef}>
      <div className="section-head">
        <h2>追问</h2>
        <span className="section-hint">
          {enabled ? '只基于当前知识包回答' : '追问尚未开放'}
        </span>
      </div>
      <form
        className="question-form"
        onSubmit={(event) => {
          event.preventDefault()
          void run(value)
        }}
      >
        <input
          type="text"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          placeholder="对这段讲解还有疑问？"
          aria-label="输入追问"
        />
        <button type="submit" disabled={loading}>
          {loading ? '提问中…' : '提问'}
        </button>
      </form>

      {notice && <p className="question-note">{notice}</p>}

      {error && (
        <div className="question-error" role="alert">
          <span>{error}</span>
          {retryable && (
            <button type="button" onClick={() => void run(asked)}>
              重试
            </button>
          )}
        </div>
      )}

      {answer && (
        <div className="question-answer">
          <p className="question-asked">你问：{asked}</p>
          <AnswerView data={answer} evidence={evidence} claims={claims} />
        </div>
      )}
    </section>
  )
}
