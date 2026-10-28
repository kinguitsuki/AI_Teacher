import { useEffect, useRef, useState } from 'react'
import { initialQuizState, isCorrect, next, pick } from '../quizState'
import type { QuizItem } from '../types'

interface Props {
  open: boolean
  items: QuizItem[]
  onClose: () => void
  onFinish: (score: number, total: number) => void
}

/** 授業の最後に出る、クイズのポップアップ。<dialog> を使うので、フォーカスの閉じ込めと ESC での閉じ方は標準の挙動になる。 */
export function QuizDialog({ open, items, onClose, onFinish }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [state, setState] = useState(() => initialQuizState(items.length))

  // 開くたびに最初から始める
  useEffect(() => {
    if (open) setState(initialQuizState(items.length))
  }, [open, items.length])

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  // 最後まで解いたら、一度だけ親へ知らせる（先生が講評を話す）
  useEffect(() => {
    if (open && state.done) onFinish(state.score, items.length)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- done になった瞬間だけ通知したい
  }, [state.done])

  const item = items[state.index]
  const answered = state.picked !== null

  return (
    <dialog
      ref={dialog}
      className="quiz-dialog"
      aria-labelledby="quiz-title"
      onCancel={(event) => {
        event.preventDefault() // ESC は、親の状態を通して閉じる
        onClose()
      }}
    >
      <header className="quiz-dialog__header">
        {/* 開いた直後のフォーカスは見出しへ（読み上げソフトがタイトルを読み、×ボタンに枠が出ない） */}
        <h2 id="quiz-title" tabIndex={-1} autoFocus>
          {state.done ? 'クイズの結果' : '確認クイズ'}
        </h2>
        {!state.done && (
          <span className="muted" aria-live="polite">
            {state.index + 1} / {items.length}
          </span>
        )}
        <button type="button" className="quiz-dialog__close" aria-label="閉じる" onClick={onClose}>
          ×
        </button>
      </header>

      {!state.done && item && (
        <div className="quiz-dialog__body">
          <progress max={items.length} value={state.index + (answered ? 1 : 0)} aria-label="進み具合" />
          <p className="quiz-dialog__question">{item.question}</p>
          <div className="quiz-dialog__choices">
            {item.choices.map((choice, i) => {
              const chosen = state.picked === i
              const correct = answered && i === item.answer_index
              return (
                <button
                  key={i}
                  type="button"
                  className={'choice' + (correct ? ' choice--correct' : '') + (chosen && !correct ? ' choice--wrong' : '')}
                  aria-pressed={chosen}
                  disabled={answered}
                  onClick={() => setState((s) => pick(s, items, i))}
                >
                  {choice}
                </button>
              )
            })}
          </div>
          {answered && (
            <p role="status" className={isCorrect(item, state.picked) ? 'ok' : 'ng'}>
              {isCorrect(item, state.picked) ? '正解！ ' : `残念、正解は「${item.choices[item.answer_index]}」。 `}
              {item.explanation}
            </p>
          )}
          <div className="quiz-dialog__actions">
            <button type="button" className="primary" disabled={!answered} onClick={() => setState((s) => next(s, items))}>
              {state.index + 1 < items.length ? '次の問題' : '結果を見る'}
            </button>
          </div>
        </div>
      )}

      {state.done && (
        <div className="quiz-dialog__body">
          <p className="quiz-dialog__score">
            <strong>{state.score}</strong> / {items.length} 問正解
          </p>
          <ol className="quiz-dialog__recap">
            {items.map((q, i) => (
              <li key={i} className={isCorrect(q, state.answers[i] ?? null) ? 'ok' : 'ng'}>
                {q.question}
                <span className="muted">
                  {' '}
                  — {isCorrect(q, state.answers[i] ?? null) ? '正解' : `不正解（正解: ${q.choices[q.answer_index]}）`}
                </span>
              </li>
            ))}
          </ol>
          <div className="quiz-dialog__actions">
            <button type="button" onClick={() => setState(initialQuizState(items.length))}>
              もう一度挑戦
            </button>
            <button type="button" className="primary" onClick={onClose}>
              授業にもどる
            </button>
          </div>
        </div>
      )}
    </dialog>
  )
}
