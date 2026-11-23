import type { toRequestItems } from './notebook'
import type { toRestoreBody } from './savedLessons'
import type { AnswerMode, AvatarSessionInfo, CurriculumSubject, EnvId, EnvironmentInfo, LessonView, McpConnector, McpItem, Media, Purpose } from './types'

// 開発時は Vite のプロキシ経由（同一オリジン）で呼ぶ。本番は VITE_API_BASE_URL にバックエンドの URL を指定する。
const BASE: string = import.meta.env.VITE_API_BASE_URL ?? ''

/** HeyGen のアバター（リアルタイムの先生）を使うか。既定は使わない（先生は、事前に作った動画・写真とブラウザの音声）。
 *  使うときだけ、ビルド時に VITE_USE_HEYGEN=true を指定する。値は公開されるので、キーなどの秘密は入れない。 */
export const USE_HEYGEN: boolean = import.meta.env.VITE_USE_HEYGEN === 'true'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// アクセスコードはメモリ上だけに保持する（localStorage などへは保存しない）
let accessCode = ''
let runtimeMode: 'demo' | 'production' = 'demo'
export function setRuntimeMode(mode: 'demo' | 'production') { runtimeMode = mode }
export function getRuntimeMode(): 'demo' | 'production' { return runtimeMode }
export function setAccessCode(code: string): void {
  accessCode = code
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('X-Runtime-Mode', runtimeMode)
  // FormData（ファイルのアップロード）は、ブラウザが境界つきの Content-Type を付けるので、こちらでは付けない
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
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

// 授業を作る環境（トップページで選ぶ）。授業を作る・アバターに接続するときに付ける。メモリ上だけ
let environment: EnvId = 'demo'
export function setEnvironment(env: EnvId): void {
  environment = env
}

export interface LibraryVideoSet {
  id: string
  title: string
  has_video2: boolean
}

export const api = {
  getCurriculum: () => request<{ subjects: CurriculumSubject[] }>('/api/curriculum'),

  getEnvironments: () => request<EnvironmentInfo[]>('/api/environments'),

  // 送るのは教材 DB の単元 ID だけ（自由入力の文章は送らない）
  createLesson: (unitId: string, purpose: Purpose = 'lesson') =>
    request<LessonView>('/api/lessons', { method: 'POST', body: JSON.stringify({ unit_id: unitId, purpose, env: environment }) }),

  // オリジナルの授業: 授業シナリオ（PDF・Markdown）を送る。サーバーは保存せず、授業を作ったら捨てる
  createOriginalLesson: (file: File, media: Media, minutes?: number, purpose: Purpose = 'lesson', focus?: string) => {
    const form = new FormData()
    form.append('file', file)
    form.append('media', media)
    form.append('purpose', purpose)
    form.append('env', environment)
    if (focus?.trim()) form.append('focus', focus.trim())
    if (minutes !== undefined) form.append('minutes', String(minutes))
    return request<LessonView>('/api/original-lessons', { method: 'POST', body: form })
  },

  // MCP 連携: 連携先の一覧 → 教材の検索 → 見つかった教材（結果の ID）から授業。教材の本文は送らない
  getMcpConnectors: () => request<McpConnector[]>('/api/mcp/connectors'),
  searchMcp: (connectorId: string, query: string) =>
    request<{ items: McpItem[] }>('/api/mcp/search', {
      method: 'POST',
      body: JSON.stringify({ connector_id: connectorId, query }),
    }),
  createMcpLesson: (itemId: string, media: Media, purpose: Purpose = 'lesson') =>
    request<LessonView>('/api/mcp-lessons', { method: 'POST', body: JSON.stringify({ item_id: itemId, media, purpose, env: environment }) }),

  // 間違いノート（このブラウザにだけ保存）の問題から、補強授業を作る。サーバーは保存せず、授業を作るためだけに使う
  createNotebookLesson: (items: ReturnType<typeof toRequestItems>, media: Media = 'slides') =>
    request<LessonView>('/api/notebook-lessons', { method: 'POST', body: JSON.stringify({ items, media, env: environment }) }),

  // お気に入りの授業を見返す: 授業の内容を送って、できあがった授業として登録してもらう（サーバーは保存しない）
  restoreSavedLesson: (body: ReturnType<typeof toRestoreBody>) =>
    request<LessonView>('/api/saved-lessons', { method: 'POST', body: JSON.stringify(body) }),

  getLesson: (id: string) => request<LessonView>(`/api/lessons/${id}`),

  chat: (id: string, message: string, mode: AnswerMode = 'direct') =>
    request<{ reply: string }>(`/api/lessons/${id}/chat`, { method: 'POST', body: JSON.stringify({ message, mode }) }),

  avatarSession: () => request<AvatarSessionInfo>(`/api/avatar/session?env=${environment}`, { method: 'POST' }),

  // ローカル環境の先生の顔画像（運営者が設定したものだけ。無ければ 404 で、画面はイラストの先生になる）
  portraitSrc: (): string => `${BASE}/api/avatar/portrait?runtime=${runtimeMode}`,
  // その単元用に作った先生の動画があればそれを、無ければ設定した 1 本を返す
  teacherVideoSrc: (lessonId?: string): string =>
    lessonId ? `${BASE}/api/lessons/${lessonId}/teacher-video?runtime=${runtimeMode}` : `${BASE}/api/avatar/video?runtime=${runtimeMode}`,
  /** 先生の声（WAV）。使えない（モック・無効）と 404 になり、呼び出し側がブラウザの読み上げに戻す */
  speech: async (text: string, signal?: AbortSignal): Promise<Blob> => {
    const headers = new Headers({ 'Content-Type': 'application/json', 'X-Runtime-Mode': runtimeMode })
    if (accessCode) headers.set('X-Demo-Code', accessCode)
    const response = await fetch(`${BASE}/api/speech`, { method: 'POST', headers, body: JSON.stringify({ text }), signal })
    if (!response.ok) throw new ApiError(response.status, await errorMessage(response))
    return response.blob()
  },
  clipSrc: (url: string): string | null => (url.startsWith('/api/clips/') ? `${BASE}${url}` : null),

  // blob: は、お気に入りに保存してあった映像（このブラウザが持っているもの）。そのまま再生する
  videoSrc2: (view: Pick<LessonView, 'video2_url'>): string | null =>
    !view.video2_url ? null : view.video2_url.startsWith('blob:') ? view.video2_url : `${BASE}${view.video2_url}?runtime=${runtimeMode}`,
  videoSrc: (view: LessonView): string | null =>
    !view.video_url ? null : view.video_url.startsWith('blob:') ? view.video_url : `${BASE}${view.video_url}?runtime=${runtimeMode}`,

  // 保管庫の映像（お気に入りの映像を、本物の映像に差し替えるときに使う）
  libraryVideos: (): Promise<LibraryVideoSet[]> => request<LibraryVideoSet[]>('/api/library/videos'),
  libraryVideoUrl: (id: string, part: 1 | 2): string => `${BASE}/api/library/videos/${id}/${part}?runtime=${runtimeMode}`,

  // 資料の画像。バックエンドが返した /api/images/ 配下のパスだけを受け付ける（それ以外の URL は表示しない）
  imageSrc: (url: string | null): string | null => (url && url.startsWith('/api/images/') ? `${BASE}${url}` : null),
}
