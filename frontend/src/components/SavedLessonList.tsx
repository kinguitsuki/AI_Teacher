import { useEffect, useRef, useState } from 'react'
import { api, type LibraryVideoSet } from '../api'
import { newestFirst, type SavedLesson } from '../savedLessons'
import { UiIcon } from './UiIcon'

const PURPOSE_LABEL = { lesson: '', weakness: '弱点の補強', practice: '対策テスト', unit_test: '単元テスト' } as const

interface Props {
  items: SavedLesson[]
  available: boolean // このブラウザで保存先（IndexedDB）が使えるか
  busy: boolean
  onOpen: (item: SavedLesson) => void
  onRemove: (item: SavedLesson) => void
  onReplaceVideo: (item: SavedLesson, set: LibraryVideoSet) => Promise<void> // 映像を、保管庫の映像に差し替える
}

/** お気に入りに保存した授業の一覧。選ぶと、保存してあった内容（と映像）で、授業をもう一度始める。 */
export function SavedLessonList({ items, available, busy, onOpen, onRemove, onReplaceVideo }: Props) {
  const [target, setTarget] = useState<SavedLesson | null>(null) // 映像を差し替える授業
  if (!available) {
    return <p className="notice">このブラウザでは、授業を保存できません（プライベートウィンドウでは使えないことがあります）。</p>
  }
  if (items.length === 0) {
    return (
      <div className="empty-state">
        <UiIcon name="star" />
        <h3>保存した授業は、まだありません</h3>
        <p className="muted">授業の画面にある「☆ お気に入りに保存」を押すと、ここに残り、何度でも見返せます。</p>
      </div>
    )
  }
  return (
    <>
      <ul className="saved-list" aria-label="保存した授業">
      {newestFirst(items).map((item) => (
        <li key={item.id} className="saved-item">
          <div className="saved-item__body">
            <strong>{item.lesson.title || item.topic}</strong>
            <span className="muted saved-item__meta">
              {[item.subject, item.grade].filter(Boolean).join('・')}
              {PURPOSE_LABEL[item.purpose] && ` ・ ${PURPOSE_LABEL[item.purpose]}`}
              {` ・ ${new Date(item.savedAt).toLocaleDateString('ja-JP')}に保存`}
            </span>
          </div>
          <span className="unit__format">
            <UiIcon name={item.media === 'video' ? 'play' : 'book'} />
            {item.media === 'video' ? (item.video ? '映像つき' : '映像なし') : '資料'}
          </span>
          {item.media === 'video' && (
            <button type="button" disabled={busy} onClick={() => setTarget(item)}>
              映像を差し替える
            </button>
          )}
          <button type="button" className="primary" disabled={busy} onClick={() => onOpen(item)}>
            見る
          </button>
          <button
            type="button"
            className="saved-item__remove"
            disabled={busy}
            aria-label={`「${item.lesson.title || item.topic}」を削除`}
            onClick={() => {
              if (window.confirm('この授業を、お気に入りから削除します。よろしいですか？')) onRemove(item)
            }}
          >
            削除
          </button>
        </li>
      ))}
      </ul>
      <ReplaceVideoDialog
        item={target}
        onClose={() => setTarget(null)}
        onChoose={async (set) => {
          if (target) await onReplaceVideo(target, set)
          setTarget(null)
        }}
      />
    </>
  )
}

/** 保管庫にある映像から選んで、お気に入りの映像を差し替える。 */
function ReplaceVideoDialog({ item, onClose, onChoose }: { item: SavedLesson | null; onClose: () => void; onChoose: (set: LibraryVideoSet) => Promise<void> }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [sets, setSets] = useState<LibraryVideoSet[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [working, setWorking] = useState<string | null>(null)

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (item && !el.open) el.showModal()
    if (!item && el.open) el.close()
    if (!item) return
    let alive = true
    setSets(null)
    setError(null)
    api
      .libraryVideos()
      .then((list) => alive && setSets(list))
      .catch(() => alive && setError('映像の一覧を取得できませんでした。本番環境に切り替えてから、もう一度お試しください。'))
    return () => {
      alive = false
    }
  }, [item])

  return (
    <dialog ref={dialog} className="settings-dialog" aria-labelledby="replace-title" onCancel={(e) => { e.preventDefault(); if (!working) onClose() }}>
      <header className="quiz-dialog__header">
        <h2 id="replace-title" tabIndex={-1}>映像を差し替える</h2>
        <button type="button" className="quiz-dialog__close" aria-label="閉じる" disabled={!!working} onClick={onClose}>×</button>
      </header>
      <div className="settings-dialog__body">
        <p className="muted">「{item?.lesson.title || item?.topic}」の映像を、サーバーに保存してある映像に入れ替えます。授業の内容と先生は、そのままです。</p>
        {error && <p role="alert" className="notice notice--error">{error}</p>}
        {!sets && !error && <p className="muted">映像の一覧を読み込んでいます…</p>}
        {sets && sets.length === 0 && <p className="muted">差し替えられる映像が、サーバーにありません。</p>}
        {sets && (
          <ul className="saved-list" aria-label="差し替える映像">
            {sets.map((set) => (
              <li key={set.id} className="saved-item">
                <div className="saved-item__body"><strong>{set.title}</strong><span className="muted saved-item__meta">{set.has_video2 ? '前半と後半の 2 本' : '1 本'}</span></div>
                <button
                  type="button"
                  className="primary"
                  disabled={!!working}
                  onClick={async () => {
                    setWorking(set.id)
                    setError(null)
                    try {
                      await onChoose(set)
                    } catch {
                      setError('差し替えられませんでした。ブラウザの空き容量を確認してください。')
                    } finally {
                      setWorking(null)
                    }
                  }}
                >
                  {working === set.id ? '差し替え中…' : 'この映像にする'}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </dialog>
  )
}
