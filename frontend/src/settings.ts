// 画面の設定。いまは「スライドと先生の幅の比」だけ。ブラウザ（localStorage）に保存する。
// 保存できない環境（プライベートウィンドウなど）でも、設定の変更はその場で効く。

export interface Settings {
  /** 資料の授業で、スライドが横幅に占める割合（%）。残りが先生。既定は 70（= 画面 7 : 先生 3） */
  screenShare: number
}

export const SCREEN_SHARE_MIN = 50
export const SCREEN_SHARE_MAX = 85
export const SCREEN_SHARE_STEP = 5
export const DEFAULT_SETTINGS: Settings = { screenShare: 70 }

const KEY = 'ai-teacher-settings'

/** 範囲に収め、刻み幅にそろえる。数値でないものは既定値にする。 */
export function clampShare(value: unknown): number {
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return DEFAULT_SETTINGS.screenShare
  const stepped = Math.round(n / SCREEN_SHARE_STEP) * SCREEN_SHARE_STEP
  return Math.min(SCREEN_SHARE_MAX, Math.max(SCREEN_SHARE_MIN, stepped))
}

/** 「画面 7 : 先生 3」のような表示用の比。 */
export function ratioLabel(share: number): string {
  const tenth = (n: number) => (Number.isInteger(n / 10) ? String(n / 10) : (n / 10).toFixed(1))
  const screen = clampShare(share)
  return `画面 ${tenth(screen)} : 先生 ${tenth(100 - screen)}`
}

export function loadSettings(storage: Pick<Storage, 'getItem'> | null = safeStorage()): Settings {
  try {
    const raw = storage?.getItem(KEY)
    if (!raw) return DEFAULT_SETTINGS
    const parsed = JSON.parse(raw) as Partial<Settings>
    return { screenShare: clampShare(parsed.screenShare ?? DEFAULT_SETTINGS.screenShare) }
  } catch {
    return DEFAULT_SETTINGS // 壊れた値は、既定に戻す
  }
}

export function saveSettings(settings: Settings, storage: Pick<Storage, 'setItem'> | null = safeStorage()): void {
  try {
    storage?.setItem(KEY, JSON.stringify({ screenShare: clampShare(settings.screenShare) }))
  } catch {
    // 保存できなくても、画面の動作には影響しない
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null // localStorage へのアクセス自体が例外になる環境
  }
}
