// クイズの進行と採点（純粋関数）。ポップアップの UI から分離してテストできるようにしている。

import type { QuizItem } from './types'

export interface QuizState {
  index: number // 今の問題（0 始まり）
  picked: number | null // 今の問題で選んだ選択肢
  answers: (number | null)[] // 各問題で選んだ選択肢（結果画面の振り返り用）
  score: number
  done: boolean
}

export function initialQuizState(total: number): QuizState {
  return { index: 0, picked: null, answers: Array<number | null>(total).fill(null), score: 0, done: false }
}

export function isCorrect(item: QuizItem, picked: number | null): boolean {
  return picked !== null && picked === item.answer_index
}

/** 選択肢を選ぶ。回答済み・終了後は何もしない（二重採点を防ぐ）。 */
export function pick(state: QuizState, items: QuizItem[], choice: number): QuizState {
  const item = items[state.index]
  if (!item || state.done || state.picked !== null) return state

  const answers = [...state.answers]
  answers[state.index] = choice
  return { ...state, picked: choice, answers, score: state.score + (isCorrect(item, choice) ? 1 : 0) }
}

/** 次の問題へ。最後の問題なら終了にする。回答前は進めない。 */
export function next(state: QuizState, items: QuizItem[]): QuizState {
  if (state.done || state.picked === null) return state
  return state.index + 1 < items.length
    ? { ...state, index: state.index + 1, picked: null }
    : { ...state, done: true }
}
