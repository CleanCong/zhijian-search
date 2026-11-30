import { useState } from 'react'

/**
 * 追问入口。当前契约里没有定义追问接口，
 * 所以这里只做界面占位，不假装调用、不编造回答。
 * 第 6 步后端给出接口后再接真实返回。
 */
export default function QuestionPanel() {
  const [value, setValue] = useState('')
  const [submitted, setSubmitted] = useState(false)

  return (
    <section className="mini-block">
      <div className="section-head">
        <h2>追问</h2>
        <span className="section-hint">接口待后端接入</span>
      </div>
      <form
        className="question-form"
        onSubmit={(event) => {
          event.preventDefault()
          if (value.trim()) setSubmitted(true)
        }}
      >
        <input
          type="text"
          value={value}
          onChange={(event) => {
            setValue(event.target.value)
            setSubmitted(false)
          }}
          placeholder="对这段讲解还有疑问？"
          aria-label="输入追问"
        />
        <button type="submit">提问</button>
      </form>
      {submitted && (
        <p className="question-note">
          演示数据阶段暂不返回答案，追问接口将在后端就绪后接入。
        </p>
      )}
    </section>
  )
}
