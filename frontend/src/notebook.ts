// 間違いノート。クイズで間違えた問題を、このブラウザ（localStorage）にだけためる。サーバーには保存しない。
// 保存できない環境（プライベートウィンドウなど）でも、画面の動作には影響しない。
// 純粋関数（applyResults など）と保存を分けてあり、前者は単体でテストしている。

import type { QuizItem } from './types'

export interface NotebookEntry {
  id: string // 問題文 + 正解の文字から作る。同じ問題は 1 つにまとまる
  question: string
  choices: string[]
  answerIndex: number
  explanation: string
  topic: string // どの授業・単元の問題か
  misses: number // 間違えた回数
  addedAt: number
}

export const NOTEBOOK_MAX = 50 // ノートに残す問題の上限。超えたら、古いものから外す
export const LESSON_MAX = 5 // 1 回の補強授業に使う問題の数（backend/app/schemas.py の NOTEBOOK_MAX_ITEMS と同じ）

// backend/app/schemas.py の NotebookItem と同じ上限。保存時にそろえておけば、補強授業の送信が 422 にならない
const LIMITS = { question: 300, choice: 120, explanation: 400, topic: 80 }
const KEY = 'ai-teacher-notebook'

export function entryId(question: string, correctChoice: string): string {
  return `${question.trim()}\n${correctChoice.trim()}`
}

/**
 * クイズの結果をノートに反映する。
 * - 間違えた問題: ノートに加える（すでにあれば、間違えた回数を増やす）
 * - 正解した問題: ノートにあれば外す（直った）
 * - 答えていない問題: 何もしない
 */
export function applyResults(
  entries: NotebookEntry[],
  topic: string,
  items: QuizItem[],
  answers: (number | null)[],
  now: number,
): NotebookEntry[] {
  let next = [...entries]
  items.forEach((item, i) => {
    const picked = answers[i] ?? null
    const correctChoice = item.choices[item.answer_index]
    if (picked === null || correctChoice === undefined) return
    const id = entryId(item.question, correctChoice)
    if (picked === item.answer_index) {
      next = next.filter((e) => e.id !== id)
      return
    }
    const found = next.find((e) => e.id === id)
    if (found) {
      next = next.map((e) => (e.id === id ? { ...e, misses: e.misses + 1 } : e))
      return
    }
    const entry = toEntry(item, topic, id, now)
    if (entry) next.push(entry)
  })
  // 上限を超えたら、古いものから外す（間違いの多い問題を優先して残す）
  return next.length > NOTEBOOK_MAX ? [...next].sort((a, b) => b.misses - a.misses || b.addedAt - a.addedAt).slice(0, NOTEBOOK_MAX) : next
}

function toEntry(item: QuizItem, topic: string, id: string, now: number): NotebookEntry | null {
  const choices = item.choices.map((c) => c.slice(0, LIMITS.choice))
  if (choices.length < 2 || choices.length > 6 || choices.some((c) => !c.trim()) || !item.question.trim()) return null
  return {
    id,
    question: item.question.slice(0, LIMITS.question),
    choices,
    answerIndex: item.answer_index,
    explanation: item.explanation.slice(0, LIMITS.explanation),
    topic: topic.slice(0, LIMITS.topic),
    misses: 1,
    addedAt: now,
  }
}

/** 単元ごとの問題数。多い順 */
export function topicsOf(entries: NotebookEntry[]): { topic: string; count: number }[] {
  const counts = new Map<string, number>()
  for (const e of entries) counts.set(e.topic, (counts.get(e.topic) ?? 0) + 1)
  return [...counts].map(([topic, count]) => ({ topic, count })).sort((a, b) => b.count - a.count)
}

/** 補強授業に使う問題。間違いが多いもの、同じなら古いものを先に、最大 LESSON_MAX 問。topic を渡せばその単元だけ */
export function pickForLesson(entries: NotebookEntry[], topic?: string): NotebookEntry[] {
  return entries
    .filter((e) => topic === undefined || e.topic === topic)
    .sort((a, b) => b.misses - a.misses || a.addedAt - b.addedAt)
    .slice(0, LESSON_MAX)
}

/** 再テストの問題にする。答えの位置を覚えてしまわないよう、選択肢の順番を入れ替える */
export function toQuizItems(entries: NotebookEntry[], random: () => number = Math.random): QuizItem[] {
  return entries.map((e) => {
    const order = e.choices.map((_, i) => i)
    for (let i = order.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1))
      ;[order[i], order[j]] = [order[j], order[i]]
    }
    return {
      question: e.question,
      choices: order.map((i) => e.choices[i]),
      answer_index: order.indexOf(e.answerIndex),
      explanation: e.explanation,
    }
  })
}

/** サーバーへ送る形（backend の NotebookItem） */
export function toRequestItems(entries: NotebookEntry[]) {
  return entries.map((e) => ({
    question: e.question,
    choices: e.choices,
    answer_index: e.answerIndex,
    explanation: e.explanation,
    topic: e.topic,
  }))
}

// ---- 保存 ----

function isEntry(value: unknown): value is NotebookEntry {
  if (typeof value !== 'object' || value === null) return false
  const e = value as Record<string, unknown>
  return (
    typeof e.id === 'string' &&
    typeof e.question === 'string' &&
    e.question.length > 0 &&
    e.question.length <= LIMITS.question &&
    Array.isArray(e.choices) &&
    e.choices.length >= 2 &&
    e.choices.length <= 6 &&
    e.choices.every((c) => typeof c === 'string' && c.trim() !== '' && c.length <= LIMITS.choice) &&
    Number.isInteger(e.answerIndex) &&
    (e.answerIndex as number) >= 0 &&
    (e.answerIndex as number) < e.choices.length &&
    typeof e.explanation === 'string' &&
    e.explanation.length <= LIMITS.explanation &&
    typeof e.topic === 'string' &&
    e.topic.length <= LIMITS.topic &&
    Number.isFinite(e.misses) &&
    Number.isFinite(e.addedAt)
  )
}

/** 壊れた値や、形の合わない問題は捨てる（localStorage は、書き換えられていることがある） */
export function loadNotebook(storage: Pick<Storage, 'getItem'> | null = safeStorage()): NotebookEntry[] {
  try {
    const raw = storage?.getItem(KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter(isEntry).slice(0, NOTEBOOK_MAX) : []
  } catch {
    return []
  }
}

export function saveNotebook(entries: NotebookEntry[], storage: Pick<Storage, 'setItem'> | null = safeStorage()): void {
  try {
    storage?.setItem(KEY, JSON.stringify(entries))
  } catch {
    // 保存できなくても、画面の動作には影響しない
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}
