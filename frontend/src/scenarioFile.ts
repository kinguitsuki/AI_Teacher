// 授業シナリオのファイルを、送る前に確かめる（サーバー側でも同じことを確かめている。ここは、早めに分かりやすく知らせるため）。

export const MAX_SCENARIO_BYTES = 5 * 1024 * 1024
// PDF・画像（写真やスキャンした学習指導案）・テキスト。種類の最終判定は、サーバーが中身で行う
export const ACCEPTED_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg', '.webp', '.txt', '.md']
export const ACCEPT_ATTRIBUTE = '.pdf,.png,.jpg,.jpeg,.webp,.txt,.md,application/pdf,image/png,image/jpeg,image/webp,text/plain,text/markdown'

// 授業の長さ。5 分刻みで 60 分まで（サーバーも同じ範囲だけ受け付ける）
export const MINUTES = { min: 5, max: 60, step: 5, initial: 45 } as const

/** 授業の長さから見込むスライドの枚数（サーバーの slide_limit と同じ。5 分に 1 枚、3〜12 枚） */
export function slideCountFor(minutes: number): number {
  return Math.max(3, Math.min(12, Math.floor(minutes / 5)))
}

/** 問題があれば、利用者に見せる文言。なければ null。 */
export function validateScenarioFile(file: { name: string; size: number }): string | null {
  const lower = file.name.toLowerCase()
  if (!ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
    return 'PDF・画像（PNG / JPEG / WebP）・テキスト（.txt / .md）のファイルを選んでください。'
  }
  if (file.size === 0) return 'ファイルが空です。'
  if (file.size > MAX_SCENARIO_BYTES) return 'ファイルが大きすぎます（5MB まで）。'
  return null
}

export function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)}MB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)}KB`
  return `${bytes}B`
}
