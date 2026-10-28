import { useEffect, useRef, useState } from 'react'

export interface ChatMessage {
  role: 'student' | 'teacher'
  text: string
}

interface Props {
  messages: ChatMessage[]
  busy: boolean
  enabled: boolean // 授業ができていれば質問できる
  voiceActive: boolean
  onSend: (text: string) => void
}

/** 先生との対話。先生の導入・解説も、生徒の質問と返答も、同じ会話として残る。 */
export function DialoguePanel({ messages, busy, enabled, voiceActive, onSend }: Props) {
  const [text, setText] = useState('')
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'nearest' })
  }, [messages, busy])

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const message = text.trim()
    if (!message || busy) return
    setText('')
    onSend(message)
  }

  return (
    <section className="card dialogue" aria-label="先生との対話">
      <h2>先生との対話</h2>
      <div className="dialogue__log" aria-live="polite">
        {messages.length === 0 && <p className="muted">授業が始まると、先生との会話がここに残ります。</p>}
        {messages.map((m, i) => (
          <p key={i} className={`bubble bubble--${m.role}`}>
            <strong>{m.role === 'student' ? 'あなた' : '先生'}</strong>
            {m.text}
          </p>
        ))}
        {busy && <p className="muted">先生が考えています…</p>}
        <div ref={endRef} />
      </div>
      <form className="dialogue__form" onSubmit={submit}>
        <input
          aria-label="先生への質問"
          value={text}
          maxLength={300}
          placeholder={enabled ? '先生に質問する（例: どうして色が変わるの？）' : '授業が始まると質問できます'}
          onChange={(e) => setText(e.target.value)}
          disabled={!enabled}
        />
        <button type="submit" className="primary" disabled={!enabled || busy || !text.trim()}>
          送る
        </button>
      </form>
      {voiceActive && <p className="muted">マイクで話しかけても、先生に質問できます。</p>}
    </section>
  )
}
