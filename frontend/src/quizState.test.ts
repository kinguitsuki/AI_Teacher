import { describe, expect, it } from 'vitest'
import { initialQuizState, isCorrect, next, pick } from './quizState'
import type { QuizItem } from './types'

const items: QuizItem[] = [
  { question: 'Q1', choices: ['a', 'b', 'c'], answer_index: 0, explanation: 'e1' },
  { question: 'Q2', choices: ['a', 'b', 'c'], answer_index: 2, explanation: 'e2' },
]

describe('クイズの進行と採点', () => {
  it('正解すると加点され、間違えると加点されない', () => {
    expect(pick(initialQuizState(2), items, 0).score).toBe(1)
    expect(pick(initialQuizState(2), items, 1).score).toBe(0)
  })

  it('同じ問題を二重に採点しない', () => {
    const once = pick(initialQuizState(2), items, 0)
    expect(pick(once, items, 0).score).toBe(1)
    expect(pick(once, items, 1).picked).toBe(0) // 回答後の選び直しは無視される
  })

  it('回答する前は次へ進めない', () => {
    const start = initialQuizState(2)
    expect(next(start, items)).toBe(start)
  })

  it('最後まで進むと終了になり、結果の振り返り用に回答が残る', () => {
    let state = initialQuizState(2)
    state = next(pick(state, items, 0), items) // Q1 正解
    expect(state.index).toBe(1)
    expect(state.picked).toBeNull()

    state = next(pick(state, items, 1), items) // Q2 不正解
    expect(state.done).toBe(true)
    expect(state.score).toBe(1)
    expect(state.answers).toEqual([0, 1])
  })

  it('終了後は操作を受け付けない', () => {
    let state = initialQuizState(2)
    state = next(pick(next(pick(state, items, 0), items), items, 2), items)
    expect(state.done).toBe(true)
    expect(pick(state, items, 0)).toBe(state)
    expect(next(state, items)).toBe(state)
  })

  it('正誤の判定', () => {
    expect(isCorrect(items[0]!, 0)).toBe(true)
    expect(isCorrect(items[0]!, 1)).toBe(false)
    expect(isCorrect(items[0]!, null)).toBe(false)
  })
})
