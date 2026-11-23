import { describe, expect, it } from 'vitest'
import { describeRecord, loadHistory, recordScore, saveHistory, summarize } from './testHistory'

const memory = () => {
  const data = new Map<string, string>()
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) }
}

describe('単元テストの成績', () => {
  it('初回は、前回も最高も同じ結果になる', () => {
    const h = recordScore({}, 'sci-1', 5, 8, 100)
    expect(h['sci-1']).toMatchObject({ last: { score: 5, total: 8 }, best: { score: 5, total: 8 }, tries: 1 })
  })

  it('最高は正答率の高いほうが残り、前回は直近になる', () => {
    let h = recordScore({}, 'sci-1', 7, 8, 100)
    h = recordScore(h, 'sci-1', 4, 8, 200)
    expect(h['sci-1'].best.score).toBe(7)
    expect(h['sci-1'].last.score).toBe(4)
    expect(h['sci-1'].tries).toBe(2)
    expect(describeRecord(h['sci-1'])).toBe('前回 4/8・最高 7/8')
  })

  it('前回が最高のときは、最高を重ねて出さない', () => {
    const h = recordScore(recordScore({}, 'sci-1', 3, 8, 100), 'sci-1', 6, 8, 200)
    expect(describeRecord(h['sci-1'])).toBe('前回 6/8')
    expect(describeRecord(undefined)).toBeNull()
  })

  it('不正な値や ID は記録しない', () => {
    expect(recordScore({}, 'sci-1', 9, 8, 1)).toEqual({})
    expect(recordScore({}, 'sci-1', 1, 0, 1)).toEqual({})
    expect(recordScore({}, '../x', 1, 2, 1)).toEqual({})
  })

  it('保存して読み戻せる。壊れた保存は空として扱う', () => {
    const store = memory()
    const h = recordScore({}, 'math-2', 6, 8, 50)
    saveHistory(h, store)
    expect(loadHistory(store)).toEqual(h)
    store.setItem('ai-teacher-unit-scores', '{"math-2":{"last":{"score":99,"total":8,"at":1}}}')
    expect(loadHistory(store)).toEqual({})
    store.setItem('ai-teacher-unit-scores', 'not json')
    expect(loadHistory(store)).toEqual({})
    expect(loadHistory(null)).toEqual({})
  })
})

describe('学習の記録の集計', () => {
  it('受けていなければ null、受けていれば単元数・回数・最高の平均を返す', () => {
    expect(summarize({})).toBeNull()
    let h = recordScore({}, 'a', 4, 8, 1) // 50%
    h = recordScore(h, 'a', 8, 8, 2) // 最高 100%
    h = recordScore(h, 'b', 4, 8, 3) // 50%
    expect(summarize(h)).toEqual({ units: 2, tries: 3, bestPercent: 75 })
  })
})
