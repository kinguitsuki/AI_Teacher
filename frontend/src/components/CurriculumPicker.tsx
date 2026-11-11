import { useEffect, useState } from 'react'
import { api } from '../api'
import { GRADES, countByGrade, filterUnits, unitsOf, type GradeFilter } from '../curriculum'
import { SUBJECTS, type CurriculumSubject, type Media, type Purpose } from '../types'
import { McpForm } from './McpForm'
import { OriginalForm } from './OriginalForm'
import { SubjectIcon } from './SubjectIcon'

/** 授業の始め方: 教材 DB の単元を選ぶ / 学校・教育機関の授業シナリオ（ファイル）から作る / MCP 連携先の教材から作る */
export type StartRequest = { unitId: string } | { original: { file: File; media: Media; minutes?: number; purpose: Purpose } } | { mcp: { itemId: string; media: Media; purpose: Purpose } }

export const ORIGINAL = 'オリジナル' // 教科ではなく、授業シナリオから作る授業
export const MCP = 'MCP連携' // 教科ではなく、外部の学習サービス（MCP）の教材から作る授業

interface Props {
  busy: boolean
  onSubmit: (request: StartRequest) => void
}

/**
 * 授業の選択画面。2 段階:
 *   ① 教科のタイル（アイコン付きのボックス）を選ぶ
 *   ② その教科の単元のタイルを、学年で絞り込んで選び、「授業を始める」を押す
 */
export function CurriculumPicker({ busy, onSubmit }: Props) {
  const [subjects, setSubjects] = useState<CurriculumSubject[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [subject, setSubject] = useState<string | null>(null)
  const [grade, setGrade] = useState<GradeFilter>('すべて')
  const [unitId, setUnitId] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  const load = () => {
    setLoadFailed(false)
    api
      .getCurriculum()
      .then((body) => setSubjects(body.subjects))
      .catch(() => setLoadFailed(true))
  }
  useEffect(load, [])

  const chooseSubject = (next: string | null) => {
    setSubject(next)
    setGrade('すべて')
    setUnitId(null)
    setQuery('')
  }

  const error = loadFailed && (
    <p role="alert" className="notice notice--error">
      教科の一覧を読み込めませんでした。{' '}
      <button type="button" onClick={load}>
        もう一度読み込む
      </button>
    </p>
  )

  // ① 教科を選ぶ
  if (subject === null) {
    return (
      <section className="card picker" aria-label="授業の選択">
        <h2>どの教科を学ぶ？</h2>
        {error}
        {!subjects && !loadFailed && <p className="muted" role="status">読み込み中…</p>}
        <div className="tiles" role="group" aria-label="教科">
          {SUBJECTS.map((s) => {
            const count = subjects ? unitsOf(subjects, s).length : 0
            return (
              <button key={s} type="button" className="tile" disabled={!subjects || count === 0} onClick={() => chooseSubject(s)}>
                <span className="tile__icon">
                  <SubjectIcon subject={s} />
                </span>
                <span className="tile__name">{s}</span>
                <span className="tile__count">{subjects ? `${count} 単元` : '…'}</span>
              </button>
            )
          })}
          {/* 学校・教育機関の授業シナリオ（PDF・Markdown）から作る授業。教材 DB を待たずに選べる */}
          <button type="button" className="tile tile--original" onClick={() => chooseSubject(ORIGINAL)}>
            <span className="tile__icon">
              <SubjectIcon subject={ORIGINAL} />
            </span>
            <span className="tile__name">{ORIGINAL}</span>
            <span className="tile__count">指導案から授業</span>
          </button>
          {/* 外部の学習サービス（MCP）の教材から作る授業。連携先は運営者が設定する */}
          <button type="button" className="tile tile--original" onClick={() => chooseSubject(MCP)}>
            <span className="tile__icon">
              <SubjectIcon subject={MCP} />
            </span>
            <span className="tile__name">{MCP}</span>
            <span className="tile__count">学習サービスから授業</span>
          </button>
        </div>
      </section>
    )
  }

  // ①'' MCP 連携: 学習サービスを選び、教材を検索して選ぶ
  if (subject === MCP) {
    return (
      <section className="card picker" aria-label="MCP 連携の授業">
        <McpForm busy={busy} onBack={() => chooseSubject(null)} onSubmit={(mcp) => onSubmit({ mcp })} />
      </section>
    )
  }

  // ①' オリジナル: 授業シナリオのファイルを選ぶ
  if (subject === ORIGINAL) {
    return (
      <section className="card picker" aria-label="オリジナルの授業">
        <OriginalForm busy={busy} onBack={() => chooseSubject(null)} onSubmit={(original) => onSubmit({ original })} />
      </section>
    )
  }

  // ② 単元を選ぶ
  const all = subjects ? unitsOf(subjects, subject) : []
  const counts = countByGrade(all)
  const needle = query.trim().toLowerCase()
  const shown = filterUnits(all, grade).filter((u) => !needle || `${u.title} ${u.summary}`.toLowerCase().includes(needle))
  const selected = shown.find((u) => u.id === unitId) ?? null

  return (
    <section className="card picker" aria-label="授業の選択">
      <div className="picker__bar">
        <div className="picker__title">
          <span className="tile__icon">
            <SubjectIcon subject={subject} />
          </span>
          <h2>{subject}の授業</h2>
        </div>
        <button type="button" disabled={busy} onClick={() => chooseSubject(null)}>
          ← 教科を選びなおす
        </button>
      </div>

      <div className="picker__tabs" role="group" aria-label="学年">
        {(['すべて', ...GRADES] as GradeFilter[]).map((g) => (
          <button
            key={g}
            type="button"
            className={'tab' + (g === grade ? ' tab--on' : '')}
            aria-pressed={g === grade}
            disabled={busy || counts[g] === 0}
            onClick={() => setGrade(g)}
          >
            {g}
            <span className="muted"> ({counts[g]})</span>
          </button>
        ))}
      </div>

      <input
        type="search"
        className="picker__search"
        placeholder="単元をさがす（例: 光合成）"
        aria-label="単元をさがす"
        value={query}
        disabled={busy}
        onChange={(e) => setQuery(e.target.value)}
      />

      {shown.length === 0 && <p className="muted">この条件の単元はまだありません。</p>}
      <ul className="units" role="radiogroup" aria-label="単元">
        {shown.map((u) => (
          <li key={u.id}>
            <button
              type="button"
              role="radio"
              aria-checked={u.id === selected?.id}
              className={'unit' + (u.id === selected?.id ? ' unit--on' : '')}
              disabled={busy}
              onClick={() => setUnitId(u.id)}
            >
              <span className="unit__title">
                {u.title} <span className="unit__grade">{u.grade}</span>
                <span className="unit__grade">{u.media === 'video' ? '映像つき' : '資料で学ぶ'}</span>
              </span>
              <span className="muted unit__summary">{u.summary}</span>
            </button>
          </li>
        ))}
      </ul>

      <div className="picker__actions">
        <button type="button" className="primary" disabled={busy || !selected} onClick={() => selected && onSubmit({ unitId: selected.id })}>
          {busy ? '準備中…' : selected ? `「${selected.title}」の授業を始める` : '単元を選んでください'}
        </button>
      </div>
    </section>
  )
}
