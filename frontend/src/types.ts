// バックエンド（backend/app/schemas.py）と対応する型。

export interface QuizItem {
  question: string
  choices: string[]
  answer_index: number
  explanation: string
}

export interface Lesson {
  allowed: boolean
  refusal_reason: string | null
  title: string
  intro: string
  explanation: string
  key_points: string[]
  quiz: QuizItem[]
  video_prompt_en: string
}

export interface Source {
  title: string
  url: string
}

export type LessonStatus = 'planning' | 'planned' | 'ready' | 'refused' | 'failed'
export type VideoStatus = 'pending' | 'generating' | 'ready' | 'skipped' | 'failed'
export type Grade = '小学生' | '中学生' | '高校生'

export interface LessonView {
  id: string
  topic: string
  status: LessonStatus
  video_status: VideoStatus
  lesson: Lesson | null
  sources: Source[]
  video_url: string | null
  mock: boolean
  message: string | null
}

export interface AvatarSessionInfo {
  mock: boolean
  session_token: string | null
  session_id: string | null
  sandbox: boolean
  max_session_seconds: number
}
