import { useState } from 'react'

/** マイクの状態。browser: ブラウザの音声認識（ボタンで 1 回ずつ聞く）/ heygen: アバター接続中（常に聞いていて、ボタンはミュート切り替え） */
export interface MicState {
  kind: 'browser' | 'heygen'
  active: boolean // browser: 聞き取り中 / heygen: マイクがオン
  interim: string // 聞き取り中の途中の文字
  error: string | null
  onToggle: () => void
}

interface Props {
  hidden?: boolean
  enabled: boolean // 授業ができていれば質問できる
  busy: boolean // 先生が答えを考えている間
  reply: string | null // 先生の最新の返答（入力欄の上に出す）
  unread: number // 会話パネルの未読件数
  mic: MicState | null // null: 声の入力が使えないブラウザ
  onSend: (text: string) => void
  onDismissReply: () => void
  onOpenChat: () => void
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </svg>
  )
}

/** 授業の画面の右下。「会話を見る」の左に質問欄とマイクがあり、パネルを開かなくても先生に質問できる。 */
export function AskBar({ hidden = false, enabled, busy, reply, unread, mic, onSend, onDismissReply, onOpenChat }: Props) {
  const [text, setText] = useState('')
  const listening = mic?.kind === 'browser' && mic.active

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const message = text.trim()
    if (!message || busy || !enabled) return
    setText('')
    onSend(message)
  }

  const placeholder = !enabled
    ? '授業が始まると質問できます'
    : listening
      ? `聞いています… ${mic?.interim ?? ''}`
      : '気になることを先生に聞こう'

  const micLabel =
    mic?.kind === 'heygen'
      ? mic.active
        ? 'マイクをミュートする'
        : 'マイクをオンにする'
      : listening
        ? '聞き取りをやめる'
        : '声で質問する'

  return (
    <div className="askbar" hidden={hidden}>
      {(busy || reply || mic?.error) && (
        <div className={'askbar__reply' + (!busy && !reply ? ' askbar__reply--error' : '')} role="status">
          {(busy || reply) && <strong>先生</strong>}
          <p>{busy ? '考えています…' : reply ?? mic?.error}</p>
          {!busy && (
            <button type="button" aria-label="閉じる" onClick={onDismissReply}>
              ×
            </button>
          )}
        </div>
      )}
      <div className="askbar__row">
        <form className="askbar__form" onSubmit={submit}>
          {mic && (
            <button
              type="button"
              className={'askbar__mic' + (mic.active ? ' askbar__mic--on' : '')}
              aria-label={micLabel}
              aria-pressed={mic.active}
              title={micLabel}
              disabled={!enabled}
              onClick={mic.onToggle}
            >
              <MicIcon />
            </button>
          )}
          <input
            aria-label="先生にすばやく質問"
            value={text}
            maxLength={300}
            disabled={!enabled}
            placeholder={placeholder}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" className="primary" disabled={!enabled || busy || !text.trim()}>
            送る
          </button>
        </form>
        <button type="button" className="chat-fab" aria-controls="dialogue-panel" aria-expanded={false} onClick={onOpenChat}>
          会話を見る
          {unread > 0 && (
            <span className="count" aria-label={`未読 ${unread} 件`}>
              {unread}
            </span>
          )}
        </button>
      </div>
    </div>
  )
}
