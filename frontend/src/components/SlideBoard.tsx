import { useEffect, useRef } from 'react'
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
  const touchX = useRef<number | null>(null)

  const go = (to: number) => {
    if (canNavigate && to >= -1 && to < slides.length && to !== index) onIndex(to)
  }

  // ←→ キーでスライドを動かす（入力欄の操作やダイアログ表示中は邪魔しない）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const t = e.target
      if (t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return
      if (document.querySelector('dialog:modal')) return
      if (e.key === 'ArrowRight') go(index + 1)
      else if (e.key === 'ArrowLeft') go(index - 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- go は index / canNavigate / slides.length に依存
  }, [index, canNavigate, slides.length])

  // スマホ: 左右のスワイプで前後へ
  const onTouchEnd = (e: React.TouchEvent) => {
    const start = touchX.current
    touchX.current = null
    if (start === null) return
    const dx = e.changedTouches[0].clientX - start
    if (Math.abs(dx) > 60) go(index + (dx < 0 ? 1 : -1))
  }

  return (
    <div
      className="board"
      aria-live="polite"
      onTouchStart={(e) => (touchX.current = e.touches[0].clientX)}
      onTouchEnd={onTouchEnd}
    >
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
          {slides.length === 0 && (
            <ol className="board__prep" aria-label="授業の準備">
              <li>教材を調べています</li>
              <li>授業を組み立てています</li>
              <li>クイズを考えています</li>
            </ol>
          )}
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
