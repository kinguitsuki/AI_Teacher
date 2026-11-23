import { useEffect, useRef } from 'react'
import {
  DEFAULT_SETTINGS,
  SCREEN_SHARE_MAX,
  SCREEN_SHARE_MIN,
  SCREEN_SHARE_STEP,
  clampShare,
  ratioLabel,
  type Settings,
} from '../settings'

interface Props {
  runtimeMode: 'demo' | 'production'
  onRuntimeMode: (mode: 'demo' | 'production') => void
  runtimeDisabled: boolean
  open: boolean
  settings: Settings
  onChange: (settings: Settings) => void
  onClose: () => void
  onOpenAdmin: () => void
}

/** 設定画面。スライドと先生の幅の比を、スライダーで変える（変更はすぐ画面に反映され、ブラウザに保存される）。 */
export function SettingsDialog({ open, settings, onChange, onClose, runtimeMode, onRuntimeMode, runtimeDisabled, onOpenAdmin }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  return (
    <dialog
      ref={dialog}
      className="settings-dialog"
      aria-labelledby="settings-title"
      onCancel={(event) => {
        event.preventDefault() // ESC は、親の状態を通して閉じる
        onClose()
      }}
    >
      <header className="quiz-dialog__header">
        <h2 id="settings-title" tabIndex={-1} autoFocus>
          設定
        </h2>
        <button type="button" className="quiz-dialog__close" aria-label="閉じる" onClick={onClose}>
          ×
        </button>
      </header>

      <div className="settings-dialog__body">
        <fieldset className="media-choice" disabled={runtimeDisabled}>
          <legend>利用モード</legend>
          <label><input type="radio" name="runtime" checked={runtimeMode === 'demo'} onChange={() => onRuntimeMode('demo')} /><span>デモ環境<span className="muted">このPCの4Bモデルが授業と壁打ちを担当します。モデルに接続できない場合はサンプル授業になります。外部AI・HeyGen APIは呼びません。</span></span></label>
          <label><input type="radio" name="runtime" checked={runtimeMode === 'production'} onChange={() => onRuntimeMode('production')} /><span>本番環境<span className="muted">サーバーに設定したAIとHeyGenの先生を利用します。API利用料が発生する場合があります。</span></span></label>
        </fieldset>
        <p className="muted">起動時は必ずデモ環境です。切り替えは授業を終了してから行えます。</p>
        <label htmlFor="screen-share">
          <strong>スライドと先生の幅の比</strong>
        </label>
        <p className="muted">資料（スライド）の授業で、画面を「スライド」と「先生」に分ける割合です。</p>

        <div className="settings-dialog__preview" aria-hidden="true">
          <span style={{ flex: settings.screenShare }}>スライド</span>
          <span style={{ flex: 100 - settings.screenShare }}>先生</span>
        </div>

        <input
          id="screen-share"
          type="range"
          min={SCREEN_SHARE_MIN}
          max={SCREEN_SHARE_MAX}
          step={SCREEN_SHARE_STEP}
          value={settings.screenShare}
          aria-valuetext={ratioLabel(settings.screenShare)}
          onChange={(e) => onChange({ ...settings, screenShare: clampShare(e.target.value) })}
        />
        <p className="settings-dialog__value" role="status">
          {ratioLabel(settings.screenShare)}
        </p>
        <p className="muted">映像の授業（理科・社会）は、映像と先生が同じ場所で入れ替わるため、この比は使いません。</p>

        <div className="settings-dialog__admin">
          <strong>運営者向け</strong>
          <p className="muted">授業の台本・映像・先生の映像・音声を、前もって作って保存します。管理トークンが必要です。本番環境でだけ使えます。</p>
          <button type="button" onClick={onOpenAdmin} disabled={runtimeMode !== 'production'}>
            管理画面を開く
          </button>
        </div>
      </div>

      <div className="quiz-dialog__actions settings-dialog__actions">
        <button type="button" onClick={() => onChange(DEFAULT_SETTINGS)}>
          既定にもどす（7 : 3）
        </button>
        <button type="button" className="primary" onClick={onClose}>
          閉じる
        </button>
      </div>
    </dialog>
  )
}
