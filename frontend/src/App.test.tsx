// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { StartRequest } from './components/CurriculumPicker'
import { QA_PROMPT_LINE, VIDEO_READY_LINE } from './lessonFlow'
import type { SavedLesson } from './savedLessons'
import { loadHistory } from './testHistory'
import type { LessonView } from './types'

// 先生の声は、テストから 1 つずつ終わらせる。interrupt() は、本物と同じく話している途中の声を終わらせる
const voice = vi.hoisted(() => {
  const state = { said: [] as string[], pending: [] as { text: string; done: () => void }[] }
  const finishAll = () => state.pending.splice(0).forEach((p) => p.done())
  const avatar = {
    videoRef: () => {}, mode: 'browser', speaking: false, muted: false, sandbox: false, notice: null,
    connect: vi.fn(async () => {}), disconnect: vi.fn(async () => {}), toggleMute: vi.fn(async () => {}),
    interrupt: vi.fn(finishAll),
    say: (text: string) => {
      state.said.push(text)
      return new Promise<void>((done) => state.pending.push({ text, done }))
    },
  }
  return { state, avatar, finishAll }
})
vi.mock('./hooks/useAvatar', () => ({ useAvatar: () => voice.avatar }))

const requests = vi.hoisted(() => ({ current: {} as Record<string, unknown> }))
vi.mock('./components/CurriculumPicker', () => ({
  CurriculumPicker: ({ onSubmit }: { onSubmit: (r: StartRequest) => void }) => (
    <div>
      {Object.entries(requests.current).map(([name, r]) => (
        <button key={name} onClick={() => onSubmit(r as StartRequest)}>{name}</button>
      ))}
    </div>
  ),
}))

import App from './App'
import { api } from './api'

const quiz = [{ question: '問題1', choices: ['ア', 'イ'], answer_index: 0, explanation: '解説' }]
const makeView = (id: string, over: Partial<LessonView> = {}): LessonView => ({
  id, topic: id, subject: '理科', grade: '中学生', media: 'video', purpose: 'lesson', references: [], sources: [],
  status: 'ready', video_status: 'skipped', video_url: null, mock: true, message: null, clips: [],
  lesson: { allowed: true, refusal_reason: null, title: `授業${id}`, intro: `導入${id}`, explanation: `解説${id}`, key_points: [], quiz, video_prompt_en: '', slides: [] },
  ...over,
})
const withVideo = { video_status: 'ready', video_url: '/api/lessons/x/video' } as const

function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((a, b) => ((resolve = a), (reject = b)))
  return { promise, resolve, reject }
}
const flush = () => act(async () => { for (let i = 0; i < 20; i++) await Promise.resolve() })
const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole('button', { name, hidden: true }))
  await flush()
}
/** いま話している声を最後まで話させる */
const finishSpeech = async () => {
  act(voice.finishAll)
  await flush()
}
const ask = async (text: string) => {
  fireEvent.change(screen.getByLabelText('先生に質問する'), { target: { value: text } })
  await click('送る')
}
const last = () => voice.state.said.at(-1)

beforeEach(() => {
  voice.state.said = []
  voice.state.pending = []
  vi.clearAllMocks()
  localStorage.clear()
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }))
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.show = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  HTMLMediaElement.prototype.play = vi.fn(async () => {})
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.load = vi.fn()
  requests.current = { A: { unitId: 'A' }, B: { unitId: 'B' } }
  vi.spyOn(api, 'createLesson').mockImplementation(async (id) => makeView(id))
  vi.spyOn(api, 'getLesson').mockImplementation(async (id) => makeView(id))
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** 授業を始めて、あいさつを終え、導入を話しているところまで */
const start = async (name: string) => {
  await click(name)
  await finishSpeech()
}

describe('退出と、次の授業への持ち越し', () => {
  it('前の授業で聞いた質問の返答は、次の授業に出ない', async () => {
    const reply = deferred<{ reply: string }>()
    const chat = vi.spyOn(api, 'chat').mockReturnValue(reply.promise)
    render(<App />)
    await start('A')
    await ask('なぜ？')
    expect(chat).toHaveBeenCalledOnce()

    await click('別の授業を選ぶ')
    expect(chat.mock.calls[0][3]?.aborted).toBe(true) // 通信も中断する
    await start('B')
    reply.resolve({ reply: 'Aの返答' })
    await flush()

    expect(screen.queryByText('Aの返答')).toBeNull()
    expect(voice.state.said).not.toContain('Aの返答')
    // 前の質問の「考え中」も残らない
    await ask('Bの質問')
    expect(chat).toHaveBeenCalledTimes(2)
    expect(chat.mock.calls[1][0]).toBe('B')
  })

  it('あいさつの途中で退出したら、導入を読まない', async () => {
    render(<App />)
    await click('A')
    expect(last()).toBe('こんにちは。')
    await click('別の授業を選ぶ')
    await finishSpeech()
    expect(voice.state.said).toEqual(['こんにちは。'])
    expect(voice.avatar.disconnect).toHaveBeenCalled()
  })

  it('授業の作成中に退出したら、遅れて返っても、授業もポーリングも始まらない', async () => {
    const created = deferred<LessonView>()
    vi.spyOn(api, 'createLesson').mockReturnValueOnce(created.promise)
    render(<App />)
    await click('A')
    await click('別の授業を選ぶ')
    created.resolve(makeView('A', { status: 'planning', lesson: null }))
    await flush()
    await act(() => new Promise((r) => setTimeout(r, 20)))

    expect(api.getLesson).not.toHaveBeenCalled()
    expect(voice.state.said).toEqual([])
    expect(screen.getByRole('button', { name: 'A' })).toBeTruthy()
  })
})

describe('授業の途中の割り込み', () => {
  it('返答を話している間に 2 問目を聞いても、その返答が終わるまで授業は再開しない', async () => {
    const second = deferred<{ reply: string }>()
    vi.spyOn(api, 'chat').mockResolvedValueOnce({ reply: '返答1' }).mockReturnValueOnce(second.promise)
    render(<App />)
    await start('A')
    await finishSpeech() // 導入が終わり、解説へ
    expect(last()).toBe('解説A')

    await ask('質問1')
    expect(last()).toBe('返答1')
    await ask('質問2')
    expect(last()).toBe('返答1') // まだ授業を再開していない
    second.resolve({ reply: '返答2' })
    await flush()
    expect(last()).toBe('返答2')
    await finishSpeech()
    expect(last()).toBe(QA_PROMPT_LINE)
  })

  it('「映像ができました」の途中で映像をとばしても、解説を最後まで話してから質問タイムになる', async () => {
    vi.spyOn(api, 'createLesson').mockResolvedValue(makeView('A', withVideo))
    vi.spyOn(api, 'getLesson').mockResolvedValue(makeView('A', withVideo))
    render(<App />)
    await start('A')
    await finishSpeech()
    expect(last()).toBe(VIDEO_READY_LINE)
    await click('映像をとばす')
    act(() => voice.state.pending.shift()!.done()) // とばしたあとで「映像ができました」が終わる
    await flush()
    expect(voice.state.said).not.toContain(QA_PROMPT_LINE)
    await finishSpeech()
    expect(last()).toBe(QA_PROMPT_LINE)
  })

  it('解説中に「もう一度見る」を押すと話を止め、見終わるまで次の台詞を話さない', async () => {
    vi.spyOn(api, 'createLesson').mockResolvedValue(makeView('A', withVideo))
    vi.spyOn(api, 'getLesson').mockResolvedValue(makeView('A', withVideo))
    render(<App />)
    await start('A')
    await finishSpeech()
    await click('映像をとばす')
    act(() => voice.state.pending.shift()!.done()) // 「映像ができました」だけを終え、解説は話している途中のまま
    await flush()
    expect(last()).toBe('解説A')

    await click('映像をもう一度見る')
    expect(voice.state.pending).toEqual([])
    expect(last()).toBe('解説A')
    fireEvent.ended(screen.getByLabelText('授業の映像'))
    await flush()
    expect(last()).toBe(QA_PROMPT_LINE)
  })
})

describe('ポーリングの失敗', () => {
  it('授業が見つからない（404）なら、「考えています」のまま待たず、失敗の画面になる', async () => {
    const { ApiError } = await import('./api')
    vi.spyOn(api, 'createLesson').mockResolvedValue(makeView('A', { status: 'planning', lesson: null }))
    vi.spyOn(api, 'getLesson').mockRejectedValue(new ApiError(404, '授業が見つかりません'))
    render(<App />)
    await click('A')
    await act(() => new Promise((r) => setTimeout(r, 20)))
    expect(screen.getByText('授業を準備できませんでした。')).toBeTruthy()
    expect(screen.getByText('授業が見つかりません')).toBeTruthy()
    expect(api.getLesson).toHaveBeenCalledOnce()
  })
})

describe('単元テスト', () => {
  const test = { purpose: 'unit_test' } as const
  const solve = async () => {
    await click(/ア$/)
    await click('結果を見る')
  }

  it('単元 A のあとに、保存した別のテストを解いても、A の成績にならない', async () => {
    const lessonB = makeView('B', test)
    requests.current = {
      A: { unitId: 'A', purpose: 'unit_test' },
      saved: { saved: { ...lessonB, savedAt: 0, video: null, video2: null } as unknown as SavedLesson },
    }
    vi.spyOn(api, 'createLesson').mockResolvedValue(makeView('A', test))
    vi.spyOn(api, 'getLesson').mockImplementation(async (id) => makeView(id, test))
    vi.spyOn(api, 'restoreSavedLesson').mockResolvedValue(lessonB)
    render(<App />)
    await start('A')
    await finishSpeech()
    await click('クイズに進む')
    await solve()
    const afterA = loadHistory()
    expect(Object.keys(afterA)).toEqual(['A'])

    await click('別の授業を選ぶ')
    await start('saved')
    await finishSpeech()
    await click('クイズに進む')
    await solve()
    expect(loadHistory()).toEqual(afterA)
  })

  it('解説中にテストを開いて閉じても、すぐに開き直さない', async () => {
    vi.spyOn(api, 'createLesson').mockResolvedValue(makeView('A', test))
    vi.spyOn(api, 'getLesson').mockResolvedValue(makeView('A', test))
    requests.current = { A: { unitId: 'A', purpose: 'unit_test' } }
    render(<App />)
    await start('A')
    await finishSpeech()
    expect(last()).toBe('解説A')
    await click('クイズに進む')
    const dialog = document.querySelector<HTMLDialogElement>('.quiz-dialog')!
    expect(dialog.open).toBe(true)
    fireEvent.click(dialog.querySelector('.quiz-dialog__close')!)
    await flush()
    expect(dialog.open).toBe(false)
  })
})
