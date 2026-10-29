import type { Media } from '../types'

interface Props {
  media: Media
  disabled: boolean
  onChange: (media: Media) => void
}

/** 授業の進め方（資料のスライド / 映像つき）の選択。オリジナルの授業と MCP 連携の授業で共通。 */
export function MediaChoice({ media, disabled, onChange }: Props) {
  return (
    <fieldset className="media-choice" disabled={disabled}>
      <legend>授業の進め方</legend>
      <label>
        <input type="radio" name="media" checked={media === 'slides'} onChange={() => onChange('slides')} />
        <span>
          <strong>資料（スライド）で進める</strong>
          <span className="muted">先生がスライドを説明します。映像は作りません（おすすめ・費用がかかりません）</span>
        </span>
      </label>
      <label>
        <input type="radio" name="media" checked={media === 'video'} onChange={() => onChange('video')} />
        <span>
          <strong>映像つきで進める</strong>
          <span className="muted">授業の映像を作ります。時間と費用がかかります</span>
        </span>
      </label>
    </fieldset>
  )
}
