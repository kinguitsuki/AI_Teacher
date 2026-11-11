import type { EnvId } from './types'

const KEY = 'ai-teacher.env'

export const DEFAULT_ENV: EnvId = 'demo'

const isEnv = (value: unknown): value is EnvId => value === 'local' || value === 'demo'

/** 前回選んだ環境。保存先（localStorage）が使えない・壊れているときは、既定のデモ。 */
export function loadEnv(): EnvId {
  try {
    const value = localStorage.getItem(KEY)
    return isEnv(value) ? value : DEFAULT_ENV
  } catch {
    return DEFAULT_ENV
  }
}

export function saveEnv(env: EnvId): void {
  try {
    localStorage.setItem(KEY, env)
  } catch {
    // 保存できなくても、画面は動く
  }
}
