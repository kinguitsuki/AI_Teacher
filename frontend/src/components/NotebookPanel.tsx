import { useState } from 'react'
import { LESSON_MAX, pickForLesson, topicsOf, type NotebookEntry } from '../notebook'
import type { Media } from '../types'
import { UiIcon } from './UiIcon'

interface Props {
  entries: NotebookEntry[]
  busy: boolean
  onStart: (picked: NotebookEntry[], media: Media) => void
  onClear: () => void
}

/**
 * 間違いノート（授業の選択画面）。クイズで間違えた問題がたまり、ここから補強授業を始める。
 * 補強授業は自動では始まらない（学習者が押したときだけ）。再テストで正解した問題は、ノートから消える。
 */
export function NotebookPanel({ entries, busy, onStart, onClear }: Props) {
  const [topic, setTopic] = useState<string | null>(null) // null = すべて
  const [media, setMedia] = useState<Media>('video') // 弱点を映像にして教える / 資料（スライド）で教える
  const topics = topicsOf(entries)
  const current = topic !== null && topics.some((t) => t.topic === topic) ? topic : null // 単元が消えたら、すべてに戻す
  const picked = pickForLesson(entries, current ?? undefined)
  const total = current === null ? entries.length : (topics.find((t) => t.topic === current)?.count ?? 0)

  return (
    <section className="notebook" aria-labelledby="notebook-title">
      <div className="notebook__head">
        <UiIcon name="book" />
        <h3 id="notebook-title">間違いノート</h3>
        <span className="notebook__count" aria-live="polite">{entries.length} 問</span>
        <span className="muted notebook__where">このブラウザにだけ保存されます</span>
      </div>

      {entries.length === 0 ? (
        <p className="muted notebook__empty">クイズで間違えた問題が、ここにたまります。補強授業のあとの再テストで正解すると、ノートから消えます。</p>
      ) : (
        <>
          <div className="notebook__topics" role="group" aria-label="単元で絞り込む">
            <button type="button" className={'tab' + (current === null ? ' tab--on' : '')} aria-pressed={current === null} onClick={() => setTopic(null)}>
              すべて<span className="muted"> ({entries.length})</span>
            </button>
            {topics.map((t) => (
              <button key={t.topic} type="button" className={'tab' + (current === t.topic ? ' tab--on' : '')} aria-pressed={current === t.topic} onClick={() => setTopic(t.topic)}>
                {t.topic || '（単元なし）'}
                <span className="muted"> ({t.count})</span>
              </button>
            ))}
          </div>
          <ul className="notebook__list" aria-label="補強する問題">
            {picked.map((e) => (
              <li key={e.id}>
                <span>{e.question}</span>
                {e.misses > 1 && <small className="muted"> ・{e.misses}回まちがえた</small>}
              </li>
            ))}
          </ul>
          <div className="notebook__media" role="group" aria-label="教わり方">
            <span className="muted">教わり方</span>
            <button type="button" className={'tab' + (media === 'video' ? ' tab--on' : '')} aria-pressed={media === 'video'} disabled={busy} onClick={() => setMedia('video')}>
              <UiIcon name="play" /> 弱点を映像にして教わる
            </button>
            <button type="button" className={'tab' + (media === 'slides' ? ' tab--on' : '')} aria-pressed={media === 'slides'} disabled={busy} onClick={() => setMedia('slides')}>
              <UiIcon name="book" /> 資料で教わる
            </button>
          </div>
          <div className="notebook__actions">
            <button type="button" className="primary" disabled={busy || picked.length === 0} onClick={() => onStart(picked, media)}>
              {busy ? '準備中…' : `この ${picked.length} 問から補強授業を作る`} <UiIcon name="arrow" />
            </button>
            <span className="muted notebook__hint">
              {total > LESSON_MAX ? `1 回に最大 ${LESSON_MAX} 問。間違いの多い順に選びます。` : '授業のあと、同じ問題で再テストします。'}
            </span>
            <button
              type="button"
              className="notebook__clear"
              disabled={busy}
              onClick={() => {
                if (window.confirm('間違いノートの問題を、すべて消します。よろしいですか？')) onClear()
              }}
            >
              ノートを空にする
            </button>
          </div>
        </>
      )}
    </section>
  )
}
