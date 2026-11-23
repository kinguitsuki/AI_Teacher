import { describe, expect, it } from 'vitest'
import { SAVED_MAX, SavedLimitError, VIDEO_MAX_BYTES, isSaved, newestFirst, saveLesson, toRestoreBody, type SavedLesson, type SavedStore } from './savedLessons'
import type { Lesson, LessonView } from './types'

const lesson: Lesson = {
  allowed: true,
  refusal_reason: null,
  title: '分数の補強',
  intro: 'いっしょに見よう',
  explanation: '通分する',
  key_points: [],
  quiz: [],
  video_prompt_en: '',
  slides: [],
}
const view = (over: Partial<LessonView> = {}): LessonView => ({
  id: 'L1', topic: '分数', subject: '間違いノート', grade: '', media: 'slides', purpose: 'weakness', references: [], status: 'ready',
  video_status: 'skipped', lesson, sources: [], video_url: null, mock: false, message: null, clips: [], ...over,
})
const memoryStore = (): SavedStore & { items: Map<string, SavedLesson> } => {
  const items = new Map<string, SavedLesson>()
  return { items, list: async () => [...items.values()], put: async (i) => void items.set(i.id, i), remove: async (id) => void items.delete(id) }
}
const noVideo = async (): Promise<Blob> => { throw new Error('呼ばれない') }

describe('お気に入りの保存', () => {
  it('資料の授業は、授業の内容だけを保存する（映像は取りに行かない）', async () => {
    const store = memoryStore()
    const saved = await saveLesson(store, 'L1', view(), noVideo, 100)
    expect(saved).toMatchObject({ id: 'L1', savedAt: 100, topic: '分数', media: 'slides', video: null })
    expect(store.items.get('L1')?.lesson.title).toBe('分数の補強')
  })

  it('映像の授業は、映像も一緒に保存する', async () => {
    const store = memoryStore()
    const blob = new Blob(['mp4'], { type: 'video/mp4' })
    const saved = await saveLesson(store, 'L2', view({ media: 'video', video_url: '/api/lessons/L2/video' }), async () => blob, 1)
    expect(saved.video).toBe(blob)
  })

  it('映像が取り出せない・大きすぎるときも、授業の内容は保存する', async () => {
    const store = memoryStore()
    const v = view({ media: 'video', video_url: '/x' })
    expect((await saveLesson(store, 'a', v, async () => { throw new Error('404') }, 1)).video).toBeNull()
    const huge = { size: VIDEO_MAX_BYTES + 1 } as Blob
    expect((await saveLesson(store, 'b', v, async () => huge, 1)).video).toBeNull()
    expect(store.items.size).toBe(2)
  })

  it('授業の準備が終わっていなければ保存できない', async () => {
    await expect(saveLesson(memoryStore(), 'x', view({ lesson: null }), noVideo, 1)).rejects.toThrow()
  })

  it('上限に達したら新しい授業は保存できないが、同じ授業の保存し直しはできる', async () => {
    const store = memoryStore()
    for (let i = 0; i < SAVED_MAX; i++) await saveLesson(store, `id${i}`, view(), noVideo, i)
    await expect(saveLesson(store, 'new', view(), noVideo, 99)).rejects.toBeInstanceOf(SavedLimitError)
    await expect(saveLesson(store, 'id0', view(), noVideo, 99)).resolves.toMatchObject({ savedAt: 99 })
    expect(store.items.size).toBe(SAVED_MAX)
  })

  it('新しい順に並べる', () => {
    const mk = (id: string, savedAt: number) => ({ id, savedAt }) as SavedLesson
    expect(newestFirst([mk('a', 1), mk('c', 3), mk('b', 2)]).map((s) => s.id)).toEqual(['c', 'b', 'a'])
  })
})

describe('見返すときの送信と検証', () => {
  it('サーバーへは授業の内容だけを送り、映像は送らない', async () => {
    const saved = await saveLesson(memoryStore(), 'L1', view({ references: ['r'] }), noVideo, 1)
    const body = toRestoreBody({ ...saved, video: new Blob(['x']) }, 'demo')
    expect(Object.keys(body).sort()).toEqual(['env', 'grade', 'lesson', 'media', 'purpose', 'references', 'subject', 'topic'])
    expect(body.lesson).toBe(lesson)
  })

  it('形の合わない保存データは捨てる', async () => {
    const good = await saveLesson(memoryStore(), 'L1', view(), noVideo, 1)
    expect(isSaved(good)).toBe(true)
    expect(isSaved({ ...good, purpose: 'hack' })).toBe(false)
    expect(isSaved({ ...good, lesson: null })).toBe(false)
    expect(isSaved({ ...good, video: 'not a blob' })).toBe(false)
    expect(isSaved(null)).toBe(false)
  })
})

describe('映像が 2 本（前半・後半）の授業', () => {
  it('後半の映像も、いっしょに保存する。後半が取り出せなくても、前半は保存する', async () => {
    const store = memoryStore()
    const first = new Blob(['a'.repeat(10)], { type: 'video/mp4' })
    const second = new Blob(['b'.repeat(10)], { type: 'video/mp4' })
    const v = view({ media: 'video', video_url: '/api/lessons/L9/video', video2_url: '/api/lessons/L9/video2' })
    const saved = await saveLesson(store, 'L9', v, async () => first, 1, async () => second)
    expect(saved.video).toBe(first)
    expect(saved.video2).toBe(second)

    const partial = await saveLesson(store, 'L10', v, async () => first, 2, async () => { throw new Error('404') })
    expect(partial.video).toBe(first)
    expect(partial.video2).toBeNull()
    expect(isSaved(saved)).toBe(true)
  })
})
