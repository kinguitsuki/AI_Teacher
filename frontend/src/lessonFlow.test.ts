import { describe, expect, it } from 'vitest'
import {
  QA_PROMPT_LINE,
  VIDEO_READY_LINE,
  initialFlowState,
  quizFinishedLine,
  step,
  type FlowEvent,
  type FlowState,
} from './lessonFlow'
import type { LessonView } from './types'

const lesson = {
  allowed: true,
  refusal_reason: null,
  title: '炎色反応',
  intro: 'どんな色になると思う？',
  explanation: '金属によって炎の色が変わるんだよ。',
  key_points: [],
  quiz: [],
  video_prompt_en: 'x',
  slides: [],
}

const readyVideo = { status: 'ready', video_status: 'ready', video_url: '/api/lessons/x/video' } as const

function view(overrides: Partial<LessonView> = {}): LessonView {
  return {
    id: 'a'.repeat(32),
    topic: '炎色反応',
    subject: '理科',
    purpose: 'lesson',
    grade: '中学生',
    references: [],
    media: 'video',
    status: 'planned',
    video_status: 'generating',
    lesson,
    sources: [],
    video_url: null,
    mock: false,
    message: null,
    clips: [],
    ...overrides,
  }
}

// イベントを順に流し、最後の状態と、途中で出た「話す文言」を返す
function run(events: FlowEvent[], from: FlowState = initialFlowState) {
  let state = from
  const said: string[] = []
  for (const event of events) {
    const result = step(state, event)
    state = result.state
    if (result.say) said.push(result.say)
  }
  return { state, said }
}

// 解説が終わって質問タイムに入るところまでを進める
const toQa = () =>
  run([
    { type: 'start' },
    { type: 'snapshot', view: view(readyVideo) },
    { type: 'speechEnded', speech: 'intro' }, // 導入が終わる
    { type: 'videoEnded' }, // 映像が終わる
    { type: 'speechEnded', speech: 'explanation' }, // 解説が終わる
  ])

describe('授業の進行', () => {
  it('テーマを送ると設計中になる', () => {
    expect(run([{ type: 'start' }]).state.phase).toBe('planning')
  })

  it('台本ができたら導入を話す。同じ状況が繰り返し届いても一度だけ', () => {
    const { state, said } = run([
      { type: 'start' },
      { type: 'snapshot', view: view() },
      { type: 'snapshot', view: view() },
      { type: 'snapshot', view: view() },
    ])
    expect(state.phase).toBe('intro')
    expect(said).toEqual([lesson.intro])
  })

  it('資料の授業（映像なし）は、導入のあとすぐ説明へ進む。説明であることを呼び出し側へ伝える', () => {
    const slidesView = view({ media: 'slides', video_status: 'skipped', status: 'ready' })
    let { state } = run([{ type: 'start' }, { type: 'snapshot', view: slidesView }])
    expect(state.phase).toBe('intro')

    const result = step(state, { type: 'speechEnded', speech: 'intro' }) // 導入が終わる
    expect(result.state.phase).toBe('explaining')
    expect(result.say).toBe(lesson.explanation)
    expect(result.explain).toBe(true) // 呼び出し側は、これを見てスライドを 1 枚ずつ説明する

    state = result.state
    expect(step(state, { type: 'speechEnded', speech: 'explanation' }).state.phase).toBe('qa') // 説明が終われば、質問タイム
  })

  it('導入が終わっても映像が生成中なら待つ。できたら映像に切り替わる', () => {
    const { state, said } = run([
      { type: 'start' },
      { type: 'snapshot', view: view() },
      { type: 'speechEnded', speech: 'intro' },
      { type: 'snapshot', view: view() }, // まだ生成中
    ])
    expect(state.phase).toBe('waiting_video')

    const next = run([{ type: 'snapshot', view: view(readyVideo) }], state)
    expect(next.state.phase).toBe('watching')
    expect(next.said).toEqual([VIDEO_READY_LINE])
    expect(said).toEqual([lesson.intro])
  })

  it('導入を話している間に映像ができても、導入を途中で切らない', () => {
    const { state } = run([{ type: 'start' }, { type: 'snapshot', view: view() }, { type: 'snapshot', view: view(readyVideo) }])
    expect(state.phase).toBe('intro')
    expect(run([{ type: 'speechEnded', speech: 'intro' }], state).state.phase).toBe('watching')
  })

  it('映像が終わったら先生が戻って解説を一度だけ話し、終わったら質問タイムへ', () => {
    const { state, said } = run([
      { type: 'start' },
      { type: 'snapshot', view: view(readyVideo) },
      { type: 'speechEnded', speech: 'intro' },
      { type: 'videoEnded' },
      { type: 'videoEnded' }, // 二重に届いても無視される
    ])
    expect(state.phase).toBe('explaining')
    expect(said).toEqual([lesson.intro, VIDEO_READY_LINE, lesson.explanation])

    const qa = run([{ type: 'speechEnded', speech: 'explanation' }], state)
    expect(qa.state.phase).toBe('qa')
    expect(qa.said).toEqual([QA_PROMPT_LINE]) // 先生が質問を促す
  })

  it('映像なし（生成失敗など）のときは、導入のあと映像を飛ばして解説へ進む', () => {
    for (const video_status of ['skipped', 'failed'] as const) {
      const { state, said } = run([
        { type: 'start' },
        { type: 'snapshot', view: view({ status: 'ready', video_status }) },
        { type: 'speechEnded', speech: 'intro' },
      ])
      expect(state.phase).toBe('explaining')
      expect(said).toEqual([lesson.intro, lesson.explanation])
    }
  })

  it('扱えない話題・失敗は、メッセージを一度だけ話して止まる', () => {
    for (const status of ['refused', 'failed'] as const) {
      const v = view({ status, lesson: null, video_status: 'pending', message: 'ごめんなさい' })
      const { state, said } = run([{ type: 'start' }, { type: 'snapshot', view: v }, { type: 'snapshot', view: v }])
      expect(state.phase).toBe(status)
      expect(said).toEqual(['ごめんなさい'])
    }
  })

  it('質問への返答など、授業の流れ以外の発話の終了は無視する', () => {
    const watching = run([{ type: 'start' }, { type: 'snapshot', view: view(readyVideo) }, { type: 'speechEnded', speech: 'intro' }]).state
    expect(watching.phase).toBe('watching')
    expect(run([{ type: 'speechEnded', speech: 'videoReady' }], watching).state.phase).toBe('watching')
  })

  it('「映像ができました」の途中で映像をとばしても、その発話の終わりを、解説の終わりと取り違えない', () => {
    const { state } = run([
      { type: 'start' },
      { type: 'snapshot', view: view(readyVideo) },
      { type: 'speechEnded', speech: 'intro' },
      { type: 'videoEnded' }, // 発話の途中でとばした
      { type: 'speechEnded', speech: 'videoReady' }, // とばしたあとに届く
    ])
    expect(state.phase).toBe('explaining')
    expect(run([{ type: 'speechEnded', speech: 'explanation' }], state).state.phase).toBe('qa')
  })

  it('話す文言には、必ず発話の種類が付く', () => {
    const intro = step(run([{ type: 'start' }]).state, { type: 'snapshot', view: view() })
    expect(intro.speech).toBe('intro')
    expect(step(intro.state, { type: 'snapshot', view: view({ status: 'failed', message: 'x' }) }).speech).toBe('notice')
  })

  it('状況を取れなくなったら、台本がなければ失敗、映像待ちなら映像なしで解説へ進む', () => {
    expect(run([{ type: 'start' }, { type: 'pollFailed' }]).state.phase).toBe('failed')

    const waiting = run([{ type: 'start' }, { type: 'snapshot', view: view() }, { type: 'speechEnded', speech: 'intro' }]).state
    expect(waiting.phase).toBe('waiting_video')
    expect(run([{ type: 'pollFailed' }], waiting).state.phase).toBe('explaining')

    // 導入の途中なら、導入は最後まで話し、そのあと解説へ
    const intro = run([{ type: 'start' }, { type: 'snapshot', view: view() }, { type: 'pollFailed' }]).state
    expect(intro.phase).toBe('intro')
    expect(run([{ type: 'speechEnded', speech: 'intro' }], intro).state.phase).toBe('explaining')
  })

  it('リセットで最初に戻る', () => {
    const { state } = run([{ type: 'start' }, { type: 'snapshot', view: view() }, { type: 'reset' }])
    expect(state).toEqual(initialFlowState)
  })
})

describe('授業の最後のクイズ', () => {
  it('質問タイムからクイズを開き、閉じると質問タイムへ戻る', () => {
    const { state } = toQa()
    expect(state.phase).toBe('qa')

    const opened = run([{ type: 'openQuiz' }], state).state
    expect(opened.phase).toBe('quiz')
    expect(run([{ type: 'quizClosed' }], opened).state.phase).toBe('qa')
  })

  it('最後まで解くと先生が講評を話し、終了になる。閉じても終了のまま', () => {
    const opened = run([{ type: 'openQuiz' }], toQa().state).state
    const done = run([{ type: 'quizFinished', score: 2, total: 2 }], opened)
    expect(done.state.phase).toBe('finished')
    expect(done.state.quizCompleted).toBe(true)
    expect(done.said).toEqual([quizFinishedLine(2, 2)])

    // 終了後に開き直して、解かずに閉じても「質問タイム」へは戻らない
    const reopened = run([{ type: 'openQuiz' }, { type: 'quizClosed' }], done.state).state
    expect(reopened.phase).toBe('finished')
  })

  it('解説の途中でも、クイズへ進める', () => {
    const { state } = run([
      { type: 'start' },
      { type: 'snapshot', view: view(readyVideo) },
      { type: 'speechEnded', speech: 'intro' },
      { type: 'videoEnded' },
    ])
    expect(state.phase).toBe('explaining')
    expect(run([{ type: 'openQuiz' }], state).state.phase).toBe('quiz')
  })

  it('授業の途中（映像の前など）ではクイズを開けない', () => {
    const { state } = run([{ type: 'start' }, { type: 'snapshot', view: view() }])
    expect(state.phase).toBe('intro')
    expect(run([{ type: 'openQuiz' }], state).state.phase).toBe('intro')
  })

  it('講評は、全問正解と、そうでない場合で変わる', () => {
    expect(quizFinishedLine(2, 2)).toContain('全問正解')
    expect(quizFinishedLine(1, 2)).toContain('2問中1問正解')
  })
})
