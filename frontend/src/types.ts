// バックエンド（backend/app/schemas.py）と対応する型。

export interface QuizItem {
  question: string
  choices: string[]
  answer_index: number
  explanation: string
}

export interface Slide {
  title: string
  points: string[]
  narration: string
  image_url: string | null // 教材 DB の資料の画像（バックエンドが決める）
  image_alt: string | null
}

export type Media = 'video' | 'slides' // 映像で見せる / 資料（まとめ・画像）で対話しながら進める
export type AnswerMode = 'think' | 'direct' // まず自分で考えてから教わる / すぐ教えてもらう（先生の質問への答え方）

export interface Lesson {
  allowed: boolean
  refusal_reason: string | null
  title: string
  intro: string
  explanation: string
  key_points: string[]
  quiz: QuizItem[]
  video_prompt_en: string
  slides: Slide[]
}

export interface Source {
  title: string
  url: string
}

export type LessonStatus = 'planning' | 'planned' | 'ready' | 'refused' | 'failed'
export type VideoStatus = 'pending' | 'generating' | 'ready' | 'skipped' | 'failed'
export type Grade = '小学生' | '中学生' | '高校生'

export const SUBJECTS = ['国語', '数学', '理科', '社会', '英語', '大学体験'] as const

export interface CurriculumUnit {
  id: string
  grade: Grade
  title: string
  summary: string
  media: Media
}

export interface CurriculumSubject {
  subject: string
  units: CurriculumUnit[]
}

/** MCP 連携で使える学習サービス（運営者が設定したもの）。URL などはサーバーが返さない */
export interface McpConnector {
  id: string
  name: string
  description: string
}

/** 連携先で見つかった教材。本文は画面へ来ない（サーバーが預かり、結果の ID で授業にする） */
export interface McpItem {
  id: string
  title: string
  summary: string
}

export type Purpose = 'lesson' | 'weakness' | 'practice' | 'unit_test' // ふつうの授業 / 弱点の補強授業 / 対策テスト / 単元テスト（教材 DB の単元から作る）

export interface LessonView {
  id: string
  topic: string
  subject: string
  grade: string
  media: Media
  purpose: Purpose
  references: string[] // 授業づくりに使った教材（単元名）
  status: LessonStatus
  video_status: VideoStatus
  lesson: Lesson | null
  sources: Source[]
  video_url: string | null
  video2_url?: string | null // 映像の後半。あれば、video_url のあとにつづけて再生する
  mock: boolean
  demo_local_ai?: boolean
  message: string | null
  clips: Clip[] // ローカル環境で、事前に作った先生の動画ができている台詞
}

// 口の同期つきの先生の動画。text と同じ台詞を読むとき、この動画を再生する
export interface Clip {
  text: string
  url: string
}

export interface AvatarSessionInfo {
  mock: boolean
  session_token: string | null
  session_id: string | null
  sandbox: boolean
  max_session_seconds: number
}

// 授業を作る環境。トップページで授業の前に選ぶ（授業の画面には、切り替えを置かない）
export type EnvId = 'local' | 'demo'
export interface EnvironmentInfo {
  id: EnvId
  label: string
  description: string
  available: boolean
  note: string | null // 使えないときの理由
}
