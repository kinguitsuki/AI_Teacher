// お気に入りの授業。授業の内容と、生成された映像（あれば）を、このブラウザ（IndexedDB）にだけ保存する。
// サーバーには保存しない（アカウントを持たない「シングルアカウント」の設計。ブラウザを変えると引き継げない）。
// 見返すときは、授業の内容をサーバーへ送って登録し直し（POST /api/saved-lessons）、映像はここにあるものを再生する。
// 保存先は SavedStore に隠してあり、純粋なロジック（saveLesson など）は、メモリ上の保存先でテストしている。

import type { EnvId, Lesson, LessonView, Media, Purpose } from './types'

export interface SavedLesson {
  id: string
  savedAt: number
  topic: string
  subject: string
  grade: string
  purpose: Purpose
  media: Media
  references: string[]
  lesson: Lesson
  video: Blob | null // 映像の授業で、生成された映像（取り出せなかったときは null）。前半
  video2?: Blob | null // 映像の後半（あれば）。前半のあとにつづけて再生する
}

export interface SavedStore {
  list(): Promise<SavedLesson[]>
  put(item: SavedLesson): Promise<void>
  remove(id: string): Promise<void>
}

export const SAVED_MAX = 30 // 保存できる授業の数
export const VIDEO_MAX_BYTES = 80 * 1024 * 1024 // 1 本の映像の大きさの上限

export class SavedLimitError extends Error {}

export const newestFirst = (items: SavedLesson[]): SavedLesson[] => [...items].sort((a, b) => b.savedAt - a.savedAt)

/**
 * 授業を保存する。同じ id（同じ授業）を保存し直したときは、上書きする。
 * fetchVideo は、映像の授業で映像を取り出す関数。失敗しても、授業の内容だけは保存する。
 */
export async function saveLesson(
  store: SavedStore,
  id: string,
  view: LessonView,
  fetchVideo: () => Promise<Blob>,
  now: number,
  fetchVideo2?: () => Promise<Blob>,
): Promise<SavedLesson> {
  const lesson = view.lesson
  if (!lesson) throw new Error('授業の準備が終わってから保存してください。')
  const existing = await store.list()
  if (!existing.some((s) => s.id === id) && existing.length >= SAVED_MAX) {
    throw new SavedLimitError(`保存できるのは ${SAVED_MAX} 件までです。使わないものを削除してください。`)
  }
  let video: Blob | null = null
  if (view.media === 'video' && view.video_url) {
    try {
      const blob = await fetchVideo()
      video = blob.size > 0 && blob.size <= VIDEO_MAX_BYTES ? blob : null
    } catch {
      video = null
    }
  }
  let video2: Blob | null = null
  if (video && view.video2_url && fetchVideo2) {
    try {
      const blob = await fetchVideo2()
      video2 = blob.size > 0 && blob.size <= VIDEO_MAX_BYTES ? blob : null
    } catch {
      video2 = null
    }
  }
  const item: SavedLesson = {
    id,
    savedAt: now,
    topic: view.topic,
    subject: view.subject,
    grade: view.grade,
    purpose: view.purpose,
    media: view.media,
    references: view.references,
    lesson,
    video,
    video2,
  }
  await store.put(item)
  return item
}

/** 見返すときにサーバーへ送る形（backend の SavedLessonRequest）。映像はブラウザが持っているので送らない */
export function toRestoreBody(item: SavedLesson, env: EnvId) {
  return {
    topic: item.topic,
    subject: item.subject,
    grade: item.grade,
    purpose: item.purpose,
    media: item.media,
    references: item.references,
    lesson: item.lesson,
    env,
  }
}

// ---- 保存先（IndexedDB） ----

const DB = 'ai-teacher'
const STORE = 'saved-lessons'

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1)
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: 'id' })
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

async function run<T>(mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open()
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode)
      const request = action(tx.objectStore(STORE))
      tx.oncomplete = () => resolve(request.result)
      tx.onerror = () => reject(tx.error)
      tx.onabort = () => reject(tx.error)
    })
  } finally {
    db.close()
  }
}

/** このブラウザの保存先。IndexedDB が使えない環境（一部のプライベートウィンドウなど）では null */
export function browserStore(): SavedStore | null {
  try {
    if (typeof indexedDB === 'undefined') return null
  } catch {
    return null
  }
  return {
    list: async () => ((await run('readonly', (s) => s.getAll())) as unknown[]).filter(isSaved),
    put: async (item) => {
      await run('readwrite', (s) => s.put(item))
      // ブラウザの空き容量の整理で消されにくくなるよう、保存を頼む（断られても、保存自体はできている）
      void navigator.storage?.persist?.().catch(() => undefined)
    },
    remove: async (id) => void (await run('readwrite', (s) => s.delete(id))),
  }
}

/** 保存先の値は書き換えられていることがある。形の合わないものは捨てる */
export function isSaved(value: unknown): value is SavedLesson {
  if (typeof value !== 'object' || value === null) return false
  const v = value as Record<string, unknown>
  const lesson = v.lesson as Record<string, unknown> | null
  return (
    typeof v.id === 'string' &&
    Number.isFinite(v.savedAt) &&
    typeof v.topic === 'string' &&
    v.topic.length > 0 &&
    typeof v.subject === 'string' &&
    typeof v.grade === 'string' &&
    (v.purpose === 'lesson' || v.purpose === 'weakness' || v.purpose === 'practice' || v.purpose === 'unit_test') &&
    (v.media === 'video' || v.media === 'slides') &&
    Array.isArray(v.references) &&
    typeof lesson === 'object' &&
    lesson !== null &&
    typeof lesson.title === 'string' &&
    typeof lesson.intro === 'string' &&
    Array.isArray(lesson.quiz) &&
    Array.isArray(lesson.slides) &&
    (v.video === null || v.video instanceof Blob) &&
    (v.video2 === undefined || v.video2 === null || v.video2 instanceof Blob)
  )
}
