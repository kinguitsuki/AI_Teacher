import { newestFirst, type SavedLesson } from '../savedLessons'
import { UiIcon } from './UiIcon'

const PURPOSE_LABEL = { lesson: '', weakness: '弱点の補強', practice: '対策テスト' } as const

interface Props {
  items: SavedLesson[]
  available: boolean // このブラウザで保存先（IndexedDB）が使えるか
  busy: boolean
  onOpen: (item: SavedLesson) => void
  onRemove: (item: SavedLesson) => void
}

/** お気に入りに保存した授業の一覧。選ぶと、保存してあった内容（と映像）で、授業をもう一度始める。 */
export function SavedLessonList({ items, available, busy, onOpen, onRemove }: Props) {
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
  )
}
