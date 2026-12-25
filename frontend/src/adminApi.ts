import { DEFAULT_TIMEOUT_MS, isTimeout, withTimeout } from './http'
import type { Lesson } from './types'

// 管理画面の API。管理トークン（運営者が決めた ADMIN_TOKEN）は、ビルドに埋め込まず、画面で入力する。
// 本物のモード固定（デモ・モックでは使えない）。
const BASE: string = import.meta.env.VITE_API_BASE_URL ?? ''

export type AdminTarget = 'lesson' | 'video' | 'teacher_video' | 'speech'

export interface AdminUnit {
  id: string
  subject: string
  grade: string
  title: string
  media: 'video' | 'slides'
  lesson: boolean
  video: boolean | null // null: 対象外（スライドの単元）
  teacher_video: boolean
  speech_done: number
  speech_total: number
  busy: boolean
  message: string | null
}

export class AdminError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'AdminError'
    this.status = status
  }
}

function statusMessage(status: number): string {
  if (status === 404) return '管理機能が無効です（サーバーに ADMIN_TOKEN が設定されていません）'
  if (status === 401) return 'トークンが正しくありません'
  if (status === 409) return 'この単元は、すでに作成中です'
  return `管理 API がエラーを返しました（${status}）`
}

const VIDEO_TIMEOUT_MS = 180_000

async function call(token: string, path: string, init: RequestInit = {}, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  headers.set('X-Runtime-Mode', 'production')
  if (init.body) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${BASE}/api/admin${path}`, { ...init, headers, signal: withTimeout(timeoutMs, init.signal) }).catch((error: unknown) => {
    throw isTimeout(error) ? new AdminError(0, '管理 API から応答がありませんでした') : error
  })
  if (!response.ok) throw new AdminError(response.status, statusMessage(response.status))
  return response
}

const unitPath = (id: string) => `/units/${encodeURIComponent(id)}`

export const adminApi = {
  units: async (token: string): Promise<AdminUnit[]> => (await call(token, '/units')).json(),

  generate: async (token: string, id: string, targets: AdminTarget[], force: boolean): Promise<void> => {
    await call(token, `${unitPath(id)}/generate`, { method: 'POST', body: JSON.stringify({ targets, force }) })
  },

  remove: async (token: string, id: string, kind: AdminTarget): Promise<void> => {
    await call(token, `${unitPath(id)}/${kind}`, { method: 'DELETE' })
  },

  lesson: async (token: string, id: string): Promise<Lesson> => (await call(token, `${unitPath(id)}/lesson`)).json(),

  /** 映像は Authorization ヘッダーが要るので、Blob にして、呼び出し側が URL.createObjectURL で再生する */
  video: async (token: string, id: string, kind: 'video' | 'teacher-video'): Promise<Blob> =>
    (await call(token, `${unitPath(id)}/${kind}`, {}, VIDEO_TIMEOUT_MS)).blob(),
}
