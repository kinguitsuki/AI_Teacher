import { api } from '../api'
import type { Slide } from '../types'

interface Props {
  title: string // 授業の題名（index が -1 のときの、はじめの画面）
  slides: Slide[]
  index: number // -1: はじめの画面 / 0〜: スライド
  canNavigate: boolean // 先生が説明していない間だけ、生徒がスライドを前後に動かせる
  onIndex: (index: number) => void
}

/** 資料の授業で、動画の代わりに画面いっぱいに出すスライド。先生が説明に合わせて切り替える。 */
export function SlideBoard({ title, slides, index, canNavigate, onIndex }: Props) {
  const slide = index >= 0 ? slides[index] : null
  const image = api.imageSrc(slide?.image_url ?? null)

  return (
    <div className="board" aria-live="polite">
      {slide ? (
        <div className="board__slide" key={index}>
          <h2>{slide.title}</h2>
          <div className={'board__body' + (image ? ' board__body--with-image' : '')}>
            <ul>
              {slide.points.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
            {image && <img src={image} alt={slide.image_alt ?? ''} />}
          </div>
        </div>
      ) : (
        <div className="board__slide board__slide--title">
          <p className="board__kicker">今日の授業</p>
          <h2>{title}</h2>
          {slides.length === 0 && <p className="muted">先生が授業を準備しています…</p>}
        </div>
      )}

      {slides.length > 0 && (
        <div
          className="board__progress"
          role="progressbar"
          aria-label="スライドの進み具合"
          aria-valuemin={0}
          aria-valuemax={slides.length}
          aria-valuenow={Math.max(index + 1, 0)}
        >
          <span style={{ width: `${(Math.max(index + 1, 0) / slides.length) * 100}%` }} />
        </div>
      )}

      {slides.length > 0 && (
        <div className="board__nav">
          <button type="button" disabled={!canNavigate || index < 0} onClick={() => onIndex(index - 1)}>
            ◀ 前へ
          </button>
          <span className="board__count">
            {Math.max(index + 1, 0)} / {slides.length}
          </span>
          <button type="button" disabled={!canNavigate || index >= slides.length - 1} onClick={() => onIndex(index + 1)}>
            次へ ▶
          </button>
        </div>
      )}
    </div>
  )
}
