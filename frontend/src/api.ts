import type { AvatarSessionInfo, CurriculumSubject, LessonView } from './types'

// 開発時は Vite のプロキシ経由（同一オリジン）で呼ぶ。本番は VITE_API_BASE_URL にバックエンドの URL を指定する。
const BASE: string = import.meta.env.VITE_API_BASE_URL ?? ''

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// アクセスコードはメモリ上だけに保持する（localStorage などへは保存しない）
let accessCode = ''
export function setAccessCode(code: string): void {
  accessCode = code
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (accessCode) headers.set('X-Demo-Code', accessCode)

  const response = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!response.ok) throw new ApiError(response.status, await errorMessage(response))
  return (await response.json()) as T
}

// サーバーの detail は日本語の文字列のことが多い。422 の検証エラー（配列）は、汎用の文言にする。
async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
  } catch {
    // 本文が JSON でない場合は下の既定メッセージを使う
  }
  return response.status === 422 ? '入力内容を確認してください。' : '通信に失敗しました。もう一度お試しください。'
}

export const api = {
  getCurriculum: () => request<{ subjects: CurriculumSubject[] }>('/api/curriculum'),

  // 送るのは教材 DB の単元 ID だけ（自由入力の文章は送らない）
  createLesson: (unitId: string) =>
    request<LessonView>('/api/lessons', { method: 'POST', body: JSON.stringify({ unit_id: unitId }) }),

  getLesson: (id: string) => request<LessonView>(`/api/lessons/${id}`),

  chat: (id: string, message: string) =>
    request<{ reply: string }>(`/api/lessons/${id}/chat`, { method: 'POST', body: JSON.stringify({ message }) }),

  avatarSession: () => request<AvatarSessionInfo>('/api/avatar/session', { method: 'POST' }),

  videoSrc: (view: LessonView): string | null => (view.video_url ? `${BASE}${view.video_url}` : null),

  // 資料の画像。バックエンドが返した /api/images/ 配下のパスだけを受け付ける（それ以外の URL は表示しない）
  imageSrc: (url: string | null): string | null => (url && url.startsWith('/api/images/') ? `${BASE}${url}` : null),
}
