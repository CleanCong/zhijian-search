import { useState } from 'react'
import { flush, track } from '../../analytics/events'

/**
 * B-2 最小反馈入口。
 *
 * 复用 `<details>` 折叠交互，不新增页面层级；分类 + 文字 + 可选评分，
 * 提交只走六类事件里的 feedback_submitted，不另造上报通道、不接第三方。
 */
const CATEGORIES = [
  '内容不准确',
  '证据不充分',
  '解释不清楚',
  '讲解有帮助',
  '其他意见',
] as const

export default function FeedbackPanel() {
  const [category, setCategory] = useState<string>(CATEGORIES[0])
  const [text, setText] = useState('')
  const [rating, setRating] = useState<number | null>(null)
  const [sent, setSent] = useState(false)

  const submit = () => {
    const clean = text.trim()
    if (!clean && rating === null) return
    track('feedback_submitted', {
      category,
      has_text: clean.length > 0,
      text: clean,
      rating,
      page: 'app',
    })
    // 反馈是低频动作，立即冲刷队列；flush 内部吞异常，不阻塞界面。
    void flush()
    setText('')
    setRating(null)
    setSent(true)
  }

  return (
    <details className="mini-block feedback-block">
      <summary>反馈这段讲解</summary>
      <p className="feedback-hint">你的意见只用于改进讲解，不会被当作新的证据或结论。</p>
      <label className="feedback-row">
        <span>类型</span>
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {CATEGORIES.map((item) => (
            <option key={item} value={item}>{item}</option>
          ))}
        </select>
      </label>
      <label className="feedback-row">
        <span>想说什么</span>
        <textarea
          value={text}
          maxLength={500}
          rows={3}
          placeholder="哪里没看懂，或哪里让你觉得不可靠？"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div className="feedback-row">
        <span>评分（可选）</span>
        <div className="feedback-rating" role="group" aria-label="可选评分">
          {[1, 2, 3, 4, 5].map((score) => (
            <button
              key={score}
              type="button"
              className={rating === score ? 'is-active' : ''}
              aria-pressed={rating === score}
              onClick={() => setRating(rating === score ? null : score)}
            >
              {score}
            </button>
          ))}
        </div>
      </div>
      <button
        type="button"
        className="feedback-submit"
        disabled={!text.trim() && rating === null}
        onClick={submit}
      >
        提交反馈
      </button>
      {sent && <p className="feedback-sent" role="status">已收到反馈，谢谢。</p>}
    </details>
  )
}
