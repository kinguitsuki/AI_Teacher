import { useState } from 'react'
import type { AnswerMode } from '../types'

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
  enabled: boolean // 授業ができていれば会話できる
  blockedReason: string | null
  busy: boolean // 先生が答えを考えている間
  reply: string | null // 先生の最新の返答（入力欄の上に出す）
  unread: number // 会話履歴の未読件数
  historyOpen: boolean
  mic: MicState | null // null: 声の入力が使えないブラウザ
  answerMode: AnswerMode // 先生の答え方（まず自分で考える / すぐ教えて）
  onAnswerMode: (mode: AnswerMode) => void
  onReveal: () => void // 問い返された後に「答えを教えて」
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

/** 何を聞けばよいか迷ったときの、ひと言の例 */
const SUGGESTIONS = ['もっと簡単に説明して', '具体的な例を教えて', 'なぜそうなるの？', 'ヒントだけ教えて']

/** 先生との1:1の会話を送る場所。隣のボタンで履歴を振り返る。 */
export function AskBar({ hidden = false, enabled, blockedReason, busy, reply, unread, historyOpen, mic, answerMode, onAnswerMode, onReveal, onSend, onDismissReply, onOpenChat }: Props) {
  const [text, setText] = useState('')
  const listening = mic?.kind === 'browser' && mic.active
  const canSend = enabled && !blockedReason && !busy

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const message = text.trim()
    if (!message || !canSend) return
    setText('')
    onSend(message)
  }

  const placeholder = !enabled
    ? '授業が始まると先生に質問できます'
    : blockedReason ?? (busy
      ? '先生が考えています…'
      : listening
        ? `聞いています… ${mic?.interim ?? ''}`
        : 'わからないことを先生に聞いてみよう')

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
          {!busy && reply && answerMode === 'think' && canSend && (
            <button type="button" className="askbar__reveal" onClick={onReveal}>
              答えを教えて
            </button>
          )}
          {!busy && (
            <button type="button" aria-label="閉じる" onClick={onDismissReply}>
              ×
            </button>
          )}
        </div>
      )}
      <div className="askbar__tools">
      {enabled && (
        <div className="askbar__mode" role="radiogroup" aria-label="先生の答え方">
          {(
            [
              ['think', 'まず自分で考える', '先生が考えるヒントをくれて、そのあと正確に教えてくれます'],
              ['direct', 'すぐ教えて', '先生がすぐに答えを教えてくれます'],
            ] as const
          ).map(([value, label, hint]) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={answerMode === value}
              title={hint}
              className={answerMode === value ? 'is-on' : ''}
              onClick={() => onAnswerMode(value)}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {canSend && !text && !listening && (
        <div className="askbar__chips" role="group" aria-label="質問の例">
          {SUGGESTIONS.map((q) => (
            <button key={q} type="button" onClick={() => onSend(q)}>
              {q}
            </button>
          ))}
        </div>
      )}
      </div>
      <div className="askbar__row">
        <form className="askbar__form" onSubmit={submit}>
          {mic && (
            <button
              type="button"
              className={'askbar__mic' + (mic.active ? ' askbar__mic--on' : '')}
              aria-label={micLabel}
              aria-pressed={mic.active}
              title={micLabel}
              disabled={!canSend}
              onClick={mic.onToggle}
            >
              <MicIcon />
            </button>
          )}
          <input
            aria-label="先生に質問する"
            value={text}
            maxLength={500}
            disabled={!enabled || !!blockedReason}
            placeholder={placeholder}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" className="primary" disabled={!canSend || !text.trim()}>
            送る
          </button>
        </form>
        <button type="button" className="chat-fab" aria-controls="dialogue-panel" aria-expanded={historyOpen} onClick={onOpenChat}>
          {historyOpen ? '履歴を閉じる' : '過去の会話を見る'}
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
