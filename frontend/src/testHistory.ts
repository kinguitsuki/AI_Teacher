// 単元テストの成績。単元ごとに「前回」と「最高」を、このブラウザ（localStorage）にだけ残す。サーバーには保存しない。
// 保存できない環境でも、画面の動作には影響しない。純粋関数（recordScore など）と保存を分けてあり、前者は単体でテストしている。

export interface UnitScore {
  score: number
  total: number
  at: number
}

export interface UnitRecord {
  last: UnitScore
  best: UnitScore
  tries: number
}

export type UnitHistory = Record<string, UnitRecord>

const KEY = 'ai-teacher-unit-scores'
const MAX_UNITS = 200 // 残す単元の数の上限。超えたら、古い受験から外す
const UNIT_ID = /^[a-z0-9-]{1,64}$/i

const ratio = (s: UnitScore) => (s.total > 0 ? s.score / s.total : 0)

/** テストの結果を加える。最高は、正答率が高いほう（同じなら新しいほう） */
export function recordScore(history: UnitHistory, unitId: string, score: number, total: number, at: number): UnitHistory {
  if (!UNIT_ID.test(unitId) || total <= 0 || score < 0 || score > total) return history
  const now: UnitScore = { score, total, at }
  const prev = history[unitId]
  const best = prev && ratio(prev.best) > ratio(now) ? prev.best : now
  const next: UnitHistory = { ...history, [unitId]: { last: now, best, tries: (prev?.tries ?? 0) + 1 } }
  const ids = Object.keys(next)
  if (ids.length > MAX_UNITS) {
    const oldest = ids.sort((a, b) => next[a].last.at - next[b].last.at)[0]
    delete next[oldest]
  }
  return next
}

/** 画面に出す一言。受けていなければ null */
export function describeRecord(record: UnitRecord | undefined): string | null {
  if (!record) return null
  const { last, best } = record
  const base = `前回 ${last.score}/${last.total}`
  return ratio(best) > ratio(last) ? `${base}・最高 ${best.score}/${best.total}` : base
}

const isScore = (v: unknown): v is UnitScore => {
  if (typeof v !== 'object' || v === null) return false
  const s = v as Record<string, unknown>
  return (
    Number.isInteger(s.score) && Number.isInteger(s.total) && Number.isFinite(s.at) &&
    (s.total as number) > 0 && (s.score as number) >= 0 && (s.score as number) <= (s.total as number)
  )
}

export function loadHistory(storage: Pick<Storage, 'getItem'> | null = safeStorage()): UnitHistory {
  try {
    const raw = storage?.getItem(KEY)
    if (!raw) return {}
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return {}
    const out: UnitHistory = {}
    for (const [id, value] of Object.entries(parsed)) {
      const r = value as Partial<UnitRecord> | null
      if (UNIT_ID.test(id) && r && isScore(r.last) && isScore(r.best) && Number.isInteger(r.tries)) {
        out[id] = { last: r.last, best: r.best, tries: r.tries as number }
      }
    }
    return out
  } catch {
    return {}
  }
}

export function saveHistory(history: UnitHistory, storage: Pick<Storage, 'setItem'> | null = safeStorage()): void {
  try {
    storage?.setItem(KEY, JSON.stringify(history))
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

export interface HistorySummary {
  units: number // テストを受けた単元の数
  tries: number // 受けた回数の合計
  bestPercent: number // 各単元の「最高」の正答率の平均（%）
}

/** ホームの「学習の記録」に出す集計。受けていなければ null */
export function summarize(history: UnitHistory): HistorySummary | null {
  const records = Object.values(history)
  if (records.length === 0) return null
  const percent = records.reduce((sum, r) => sum + ratio(r.best), 0) / records.length
  return { units: records.length, tries: records.reduce((n, r) => n + r.tries, 0), bestPercent: Math.round(percent * 100) }
}
