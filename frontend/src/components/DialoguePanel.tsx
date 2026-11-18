import { useEffect, useRef } from 'react'

export interface ChatMessage {
  role: 'student' | 'teacher'
  text: string
}

interface Props {
  messages: ChatMessage[]
  busy: boolean
}

/** 先生の授業中の発話と、生徒との1:1の会話を振り返る履歴。 */
export function DialoguePanel({ messages, busy }: Props) {
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'nearest' })
  }, [messages, busy])

  return (
    <section className="card dialogue" aria-label="過去の会話">
      <h2>過去の会話</h2>
      <p className="dialogue__intro">先生の話と、あなたとの1:1のやり取りを振り返れます。</p>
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
      <p className="dialogue__hint muted">先生への新しいメッセージは、画面下の入力欄から送れます。</p>
    </section>
  )
}
