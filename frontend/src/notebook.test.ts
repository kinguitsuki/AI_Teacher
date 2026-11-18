import { describe, expect, it } from 'vitest'
import {
  LESSON_MAX,
  NOTEBOOK_MAX,
  applyResults,
  entryId,
  loadNotebook,
  pickForLesson,
  saveNotebook,
  toQuizItems,
  toRequestItems,
  topicsOf,
  type NotebookEntry,
} from './notebook'
import type { QuizItem } from './types'

const q = (n: number, answer = 0): QuizItem => ({ question: `問${n}`, choices: ['あ', 'い', 'う'], answer_index: answer, explanation: `解説${n}` })
const memory = () => {
  const data = new Map<string, string>()
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) }
}

describe('間違いノートへの反映', () => {
  it('間違えた問題だけが加わり、正解した問題は加わらない', () => {
    const notebook = applyResults([], '分数', [q(1), q(2)], [1, 0], 100)
    expect(notebook).toHaveLength(1)
    expect(notebook[0]).toMatchObject({ question: '問1', topic: '分数', misses: 1, answerIndex: 0 })
  })

  it('答えていない問題は、何もしない', () => {
    expect(applyResults([], '分数', [q(1)], [null], 1)).toEqual([])
  })

  it('同じ問題をもう一度間違えたら、重複させず、間違えた回数を増やす', () => {
    const once = applyResults([], '分数', [q(1)], [1], 100)
    const twice = applyResults(once, '別の題', [q(1)], [2], 200)
    expect(twice).toHaveLength(1)
    expect(twice[0]).toMatchObject({ misses: 2, topic: '分数', addedAt: 100 })
  })

  it('ノートの問題に正解したら、ノートから外れる（直った）', () => {
    const once = applyResults([], '分数', [q(1), q(2)], [1, 1], 100)
    const after = applyResults(once, '分数', [q(1)], [0], 200)
    expect(after.map((e) => e.question)).toEqual(['問2'])
  })

  it('上限を超えたら、間違いの多い問題を残して、あふれた分を外す', () => {
    const many = Array.from({ length: NOTEBOOK_MAX + 3 }, (_, i) => q(i))
    const notebook = applyResults([], 't', many, many.map(() => 1), 1)
    expect(notebook).toHaveLength(NOTEBOOK_MAX)
    const again = applyResults(notebook, 't', [q(0)], [1], 2) // 問0 は 2 回目の間違い
    expect(again.find((e) => e.id === entryId('問0', 'あ'))?.misses).toBe(2)
  })

  it('長すぎる文章は上限にそろえる（サーバーが断らないように）', () => {
    const long: QuizItem = { question: 'あ'.repeat(500), choices: ['x'.repeat(200), 'y'], answer_index: 0, explanation: 'e'.repeat(900) }
    const [e] = applyResults([], 't'.repeat(200), [long], [1], 1)
    expect([e.question.length, e.choices[0].length, e.explanation.length, e.topic.length]).toEqual([300, 120, 400, 80])
  })
})

describe('補強授業・再テストの材料', () => {
  const entries = (specs: [string, string, number, number][]): NotebookEntry[] =>
    specs.map(([question, topic, misses, addedAt]) => ({ id: question, question, choices: ['a', 'b', 'c'], answerIndex: 1, explanation: '', topic, misses, addedAt }))

  it('補強授業には、間違いの多い問題から最大 5 問を選ぶ', () => {
    const list = entries(Array.from({ length: 8 }, (_, i) => [`問${i}`, 't', i === 7 ? 3 : 1, i]))
    const picked = pickForLesson(list)
    expect(picked).toHaveLength(LESSON_MAX)
    expect(picked[0].question).toBe('問7')
  })

  it('単元を指定すると、その単元の問題だけを選ぶ', () => {
    const list = entries([['a', 'x', 1, 1], ['b', 'y', 1, 2], ['c', 'x', 1, 3]])
    expect(pickForLesson(list, 'x').map((e) => e.question)).toEqual(['a', 'c'])
    expect(topicsOf(list)).toEqual([{ topic: 'x', count: 2 }, { topic: 'y', count: 1 }])
  })

  it('再テストは選択肢を入れ替えても、正解の位置が合っている', () => {
    const [item] = toQuizItems(entries([['問', 't', 1, 1]]), () => 0)
    expect([...item.choices].sort()).toEqual(['a', 'b', 'c'])
    expect(item.choices[item.answer_index]).toBe('b')
  })

  it('サーバーへ送る形に変える', () => {
    expect(toRequestItems(entries([['問', 't', 1, 1]]))).toEqual([{ question: '問', choices: ['a', 'b', 'c'], answer_index: 1, explanation: '', topic: 't' }])
  })
})

describe('保存と読み込み', () => {
  it('保存したものを読み戻せる', () => {
    const storage = memory()
    const notebook = applyResults([], '分数', [q(1)], [1], 100)
    saveNotebook(notebook, storage)
    expect(loadNotebook(storage)).toEqual(notebook)
  })

  it('壊れた値・形の合わない問題は捨てる', () => {
    const storage = memory()
    storage.setItem('ai-teacher-notebook', JSON.stringify([{ id: 'x' }, { ...applyResults([], 't', [q(1)], [1], 1)[0] }, 'text', null]))
    expect(loadNotebook(storage)).toHaveLength(1)
    storage.setItem('ai-teacher-notebook', '{broken')
    expect(loadNotebook(storage)).toEqual([])
    expect(loadNotebook(null)).toEqual([])
  })

  it('保存先が無くても例外にならない', () => {
    expect(() => saveNotebook([], null)).not.toThrow()
    expect(() => saveNotebook([], { setItem: () => { throw new Error('quota') } })).not.toThrow()
  })
})
