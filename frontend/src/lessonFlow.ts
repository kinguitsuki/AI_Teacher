// 授業の進行を決める「純粋な」状態機械。UI・HeyGen・ネットワークには依存しない。
//
// 授業の流れ:
//   先生が導入を話す（この間に映像を生成）→ 映像に切り替わる → 先生が戻って解説
//   → 質問タイム（生徒がいつでも質問できる）→ 授業の最後にクイズ（ポップアップ）→ 終了
//
// step() は「次の状態」と「アバターに話させる文言（あれば）」を返す。副作用（実際に話す）は呼び出し側が行う。

import type { LessonView } from './types'

export type Phase =
  | 'idle'
  | 'planning' // 授業を設計中
  | 'intro' // 先生が導入を話している（映像は裏で生成中）
  | 'waiting_video' // 導入は終わったが、映像がまだ
  | 'watching' // 映像に切り替わって視聴中（先生の画面と入れ替わる）
  | 'explaining' // 先生が戻って解説している
  | 'qa' // 質問タイム
  | 'quiz' // クイズのポップアップを開いている
  | 'finished' // クイズまで終わった（質問はまだできる）
  | 'refused'
  | 'failed'

// 授業の流れの中で先生が話す発話の種類。話し終えたときに、どの発話が終わったのかを見分けるために使う
export type SpeechKind = 'intro' | 'videoReady' | 'explanation' | 'qaPrompt' | 'quizResult' | 'notice'

export interface FlowState {
  phase: Phase
  view: LessonView | null
  introStarted: boolean
  explanationStarted: boolean
  quizCompleted: boolean
}

export type FlowEvent =
  | { type: 'start' } // 生徒がテーマを送信した
  | { type: 'snapshot'; view: LessonView } // ポーリングで授業の最新状況が届いた
  | { type: 'pollFailed' } // 授業の状況を取れなくなった（ポーリングをあきらめた）
  | { type: 'speechEnded'; speech: SpeechKind } // 授業の流れの発話が終わった
  | { type: 'videoEnded' } // 映像の再生が終わった
  | { type: 'openQuiz' } // クイズを開いた
  | { type: 'quizClosed' } // クイズを（最後まで解かずに）閉じた
  | { type: 'quizFinished'; score: number; total: number } // クイズを最後まで解いた
  | { type: 'reset' }

export interface FlowResult {
  state: FlowState
  say: string | null
  /** say の種類。話し終えたら、同じ値を speechEnded に付けて返す（say があるときは必ずある） */
  speech?: SpeechKind
  /** say が「授業の解説」のとき true。資料（スライド）の授業では、解説の代わりにスライドを 1 枚ずつ説明する。 */
  explain?: boolean
}

export const VIDEO_READY_LINE = '映像ができました。予想と比べながら、よく見てみましょう。'
export const QA_PROMPT_LINE = 'ここまでで、わからないことはありますか？ 質問がなければ、クイズに挑戦してみましょう。'

export function quizFinishedLine(score: number, total: number): string {
  if (total > 0 && score === total) {
    return '全問正解です、すごい！ 今日の授業はここまで。まだ気になることがあれば、いつでも質問してくださいね。'
  }
  return `${total}問中${score}問正解でした。間違えたところは、質問してくれたらもう一度説明しますよ。`
}

export const initialFlowState: FlowState = {
  phase: 'idle',
  view: null,
  introStarted: false,
  explanationStarted: false,
  quizCompleted: false,
}

export function step(state: FlowState, event: FlowEvent): FlowResult {
  switch (event.type) {
    case 'reset':
      return { state: initialFlowState, say: null }

    case 'start':
      return { state: { ...initialFlowState, phase: 'planning' }, say: null }

    case 'snapshot':
      return onSnapshot({ ...state, view: event.view })

    case 'pollFailed':
      return onPollFailed(state)

    case 'speechEnded':
      // 段階と発話の種類の両方が合うときだけ進む。「映像ができました」の途中で映像をとばすと、
      // その発話の終わりは解説中に届くが、解説が終わったわけではない
      if (state.phase === 'intro' && event.speech === 'intro') return advanceFromWaiting({ ...state, phase: 'waiting_video' })
      if (state.phase === 'explaining' && event.speech === 'explanation') {
        return { state: { ...state, phase: 'qa' }, say: QA_PROMPT_LINE, speech: 'qaPrompt' }
      }
      return { state, say: null }

    case 'videoEnded':
      return state.phase === 'watching' ? startExplanation(state) : { state, say: null }

    case 'openQuiz':
      return state.phase === 'explaining' || state.phase === 'qa' || state.phase === 'finished'
        ? { state: { ...state, phase: 'quiz' }, say: null }
        : { state, say: null }

    case 'quizClosed':
      return state.phase === 'quiz'
        ? { state: { ...state, phase: state.quizCompleted ? 'finished' : 'qa' }, say: null }
        : { state, say: null }

    case 'quizFinished':
      return state.phase === 'quiz' || state.phase === 'finished'
        ? { state: { ...state, phase: 'finished', quizCompleted: true }, say: quizFinishedLine(event.score, event.total), speech: 'quizResult' }
        : { state, say: null }
  }
}

function onSnapshot(state: FlowState): FlowResult {
  const view = state.view
  if (!view) return { state, say: null }

  if (view.status === 'refused' || view.status === 'failed') {
    // 同じ状況のスナップショットが繰り返し届いても、一度しか話さない
    if (state.phase === view.status) return { state, say: null }
    return { state: { ...state, phase: view.status }, say: view.message, speech: 'notice' }
  }

  if (view.lesson && !state.introStarted && state.phase === 'planning') {
    return { state: { ...state, phase: 'intro', introStarted: true }, say: view.lesson.intro, speech: 'intro' }
  }

  return state.phase === 'waiting_video' ? advanceFromWaiting(state) : { state, say: null }
}

// 状況を取れなくなったとき。台本がまだなら授業は始められない。台本があれば、映像なしで最後まで進める
function onPollFailed(state: FlowState): FlowResult {
  if (state.phase === 'planning') return { state: { ...state, phase: 'failed' }, say: null }
  if (!state.view) return { state, say: null }
  const next = { ...state, view: withoutVideo(state.view) }
  return state.phase === 'waiting_video' ? advanceFromWaiting(next) : { state: next, say: null }
}

/** 映像がまだできていない授業を、「映像なし」にする（待ち続けない・「準備中」を出し続けない） */
export function withoutVideo(view: LessonView): LessonView {
  return view.video_status === 'pending' || view.video_status === 'generating' ? { ...view, video_status: 'failed' } : view
}

// 導入が終わったあと、映像の状況に応じて「映像へ切り替える」か「映像なしで解説へ進む」かを決める
function advanceFromWaiting(state: FlowState): FlowResult {
  const view = state.view
  if (!view) return { state, say: null }

  if (view.video_status === 'ready' && view.video_url) {
    return { state: { ...state, phase: 'watching' }, say: VIDEO_READY_LINE, speech: 'videoReady' }
  }
  if (view.video_status === 'skipped' || view.video_status === 'failed') {
    return startExplanation(state)
  }
  return { state: { ...state, phase: 'waiting_video' }, say: null } // pending / generating: もう少し待つ
}

function startExplanation(state: FlowState): FlowResult {
  const lesson = state.view?.lesson
  if (!lesson || state.explanationStarted) return { state, say: null }
  return { state: { ...state, phase: 'explaining', explanationStarted: true }, say: lesson.explanation, speech: 'explanation', explain: true }
}
