import { UiIcon } from './UiIcon'

interface Props {
  title: string // 「自分の教材で学ぶ」など
  savedCount: number
  busy: boolean
  onBack: () => void
  onNew: () => void
  onSaved: () => void
}

/** 「オリジナル」「MCP連携」の最初の画面。新しく授業を作るか、お気に入りに保存した授業を見返すかを選ぶ。 */
export function SourceChoice({ title, savedCount, busy, onBack, onNew, onSaved }: Props) {
  return (
    <div className="source-choice">
      <div className="picker__bar">
        <div className="picker__title">
          <div>
            <h1>{title}</h1>
            <p className="muted">新しく授業を作りますか？ それとも、保存した授業を見返しますか？</p>
          </div>
        </div>
        <button type="button" disabled={busy} onClick={onBack}>
          ← 教科を選びなおす
        </button>
      </div>
      <div className="custom-learning__grid">
        <button type="button" className="custom-card" disabled={busy} onClick={onNew}>
          <span className="custom-card__icon"><UiIcon name="spark" /></span>
          <span>
            <strong>新しく授業を作る</strong>
            <span className="muted">教材や検索から、新しい授業をつくります。</span>
          </span>
          <UiIcon name="arrow" />
        </button>
        <button type="button" className="custom-card" disabled={busy} onClick={onSaved}>
          <span className="custom-card__icon"><UiIcon name="star" /></span>
          <span>
            <strong>保存した授業を見る <small>{savedCount} 件</small></strong>
            <span className="muted">お気に入りにした授業を、もう一度見返します。</span>
          </span>
          <UiIcon name="arrow" />
        </button>
      </div>
    </div>
  )
}
