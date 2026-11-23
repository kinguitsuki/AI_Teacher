import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api, type LibraryVideoSet } from '../api'
import { GRADES, countByGrade, filterUnits, unitsOf, type GradeFilter } from '../curriculum'
import { SUBJECTS, type CurriculumSubject, type Media, type Purpose } from '../types'
import type { NotebookEntry } from '../notebook'
import type { SavedLesson } from '../savedLessons'
import { describeRecord, type UnitHistory } from '../testHistory'
import { McpForm } from './McpForm'
import { OriginalForm } from './OriginalForm'
import { SavedLessonList } from './SavedLessonList'
import { SourceChoice } from './SourceChoice'
import { SubjectIcon } from './SubjectIcon'
import { LearningIntro } from './LearningIntro'
import { UiIcon } from './UiIcon'

const SUBJECT_COPY: Record<string, { label: string; description: string; color: string }> = {
  国語: { label: 'JAPANESE', description: 'ことばの力を育てよう', color: 'rose' },
  数学: { label: 'MATHEMATICS', description: '考える楽しさを見つけよう', color: 'blue' },
  理科: { label: 'SCIENCE', description: '身のまわりの不思議を探ろう', color: 'green' },
  社会: { label: 'SOCIAL STUDIES', description: '世界とつながる学びを', color: 'amber' },
  英語: { label: 'ENGLISH', description: '新しいことばで世界を広げよう', color: 'violet' },
  大学体験: { label: 'UNIVERSITY', description: '論文を読んで、大学の学びを体験しよう', color: 'rose' },
}

/**
 * 授業の始め方: 教材 DB の単元を選ぶ / 学校・教育機関の授業シナリオ（ファイル）から作る / MCP 連携先の教材から作る /
 * 間違いノートから補強授業を作る / お気に入りに保存した授業を見返す
 */
export type StartRequest =
  | { unitId: string; purpose?: 'lesson' | 'unit_test' } // unit_test: その単元のテスト（自己学習）
  | { original: { file: File; media: Media; minutes?: number; purpose: Purpose; focus?: string } }
  | { mcp: { itemId: string; media: Media; purpose: Purpose } }
  | { notebook: NotebookEntry[]; media: Media }
  | { saved: SavedLesson }

export const ORIGINAL = 'オリジナル' // 教科ではなく、授業シナリオから作る授業
export const MCP = 'MCP連携' // 教科ではなく、外部の学習サービス（MCP）の教材から作る授業

interface Props {
  busy: boolean
  pdfSupported: boolean
  onSubmit: (request: StartRequest) => void
  notebook?: ReactNode // 教科を選ぶ画面に出す、間違いノート
  saved: SavedLesson[] // お気に入りに保存した授業
  savedAvailable: boolean // このブラウザで保存先が使えるか
  onRemoveSaved: (item: SavedLesson) => void
  onReplaceVideo: (item: SavedLesson, set: LibraryVideoSet) => Promise<void>
  history?: UnitHistory // 単元テストの成績（前回・最高）
}

/**
 * 授業の選択画面。2 段階:
 *   ① 教科のタイル（アイコン付きのボックス）を選ぶ
 *   ② その教科の単元のタイルを、学年で絞り込んで選び、「授業を始める」を押す
 */
export function CurriculumPicker({ busy, pdfSupported, onSubmit, notebook, saved, savedAvailable, onRemoveSaved, onReplaceVideo, history = {} }: Props) {
  const [subjects, setSubjects] = useState<CurriculumSubject[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [subject, setSubject] = useState<string | null>(null)
  const [grade, setGrade] = useState<GradeFilter>('すべて')
  const [unitId, setUnitId] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [homeQuery, setHomeQuery] = useState('')
  const [mode, setMode] = useState<'choose' | 'new' | 'saved'>('choose') // オリジナル・MCP連携: 新しく作る / 保存した授業を見る
  const sectionRef = useRef<HTMLElement>(null)
  const didNavigate = useRef(false)

  useEffect(() => {
    if (!didNavigate.current) return
    sectionRef.current?.focus({ preventScroll: true })
    sectionRef.current?.scrollIntoView({ block: 'start' })
  }, [subject])

  const load = () => {
    setLoadFailed(false)
    api
      .getCurriculum()
      .then((body) => setSubjects(body.subjects))
      .catch(() => setLoadFailed(true))
  }
  useEffect(load, [])

  const chooseSubject = (next: string | null) => {
    didNavigate.current = true
    setSubject(next)
    setGrade('すべて')
    setUnitId(null)
    setQuery('')
    setMode('choose')
  }

  const openUnit = (nextSubject: string, nextUnitId: string) => {
    chooseSubject(nextSubject)
    setUnitId(nextUnitId)
  }

  const homeNeedle = homeQuery.trim().toLocaleLowerCase('ja')
  const homeMatches = homeNeedle && subjects
    ? subjects.flatMap((group) => group.units
        .filter((unit) => `${group.subject} ${unit.grade} ${unit.title} ${unit.summary}`.toLocaleLowerCase('ja').includes(homeNeedle))
        .map((unit) => ({ subject: group.subject, unit })))
    : []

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
      <>
      <LearningIntro />
      <section id="curriculum" ref={sectionRef} tabIndex={-1} className="picker picker--subjects" aria-label="授業の選択">
        <div className="section-heading"><div><p className="eyebrow">LET'S LEARN</p><h2>今日は、何を学ぼう？</h2><p className="muted">教科を選ぶか、学びたいことを検索してください。</p></div><span className="section-heading__meta">教科から選ぶ</span></div>
        {error}
        {!subjects && !loadFailed && <p className="muted" role="status"><span className="spinner" aria-hidden="true" /> 教材を読み込んでいます…</p>}
        <div className="home-search">
          <label htmlFor="home-unit-search">学びたいことから探す</label>
          <div className="home-search__field"><UiIcon name="search" /><input id="home-unit-search" type="search" value={homeQuery} disabled={busy || !subjects} onChange={(event) => setHomeQuery(event.target.value)} placeholder="例：一次方程式、光合成、現在完了形" /></div>
          {homeNeedle && subjects && (
            <div className="home-search__results" role="region" aria-label="単元の検索結果">
              <p role="status">{homeMatches.length ? `${homeMatches.length}件の単元が見つかりました` : '該当する単元がありません。別の言葉で探してください。'}</p>
              {homeMatches.length > 0 && <ul>{homeMatches.slice(0, 8).map(({ subject: matchSubject, unit }) => <li key={unit.id}><button type="button" disabled={busy} onClick={() => openUnit(matchSubject, unit.id)}><span><small>{matchSubject} ・ {unit.grade}</small><strong>{unit.title}</strong><span>{unit.summary}</span></span><UiIcon name="arrow" /></button></li>)}</ul>}
              {homeMatches.length > 8 && <p>最初の8件を表示しています。言葉を追加すると絞り込めます。</p>}
            </div>
          )}
        </div>
        <div className="tiles" role="group" aria-label="教科">
          {SUBJECTS.map((s) => {
            const count = subjects ? unitsOf(subjects, s).length : 0
            return (
              <button key={s} type="button" className={`tile tile--${SUBJECT_COPY[s].color}`} disabled={busy || !subjects || count === 0} onClick={() => chooseSubject(s)}>
                <span className="tile__icon">
                  <SubjectIcon subject={s} />
                </span>
                <span className="tile__name">{s}</span>
                <span className="tile__english">{SUBJECT_COPY[s].label}</span>
                <span className="tile__description">{SUBJECT_COPY[s].description}</span>
                <span className="tile__bottom"><span className="tile__count">{subjects ? `${count} 単元` : '読み込み中'}</span><UiIcon name="arrow" /></span>
              </button>
            )
          })}
        </div>
        {notebook}
        <div className="custom-learning">
          <div className="custom-learning__heading"><UiIcon name="spark" /><h3>もっと、自分に合った学びを</h3><span className="muted">手元の教材や、苦手な問題からも。</span></div>
          <div className="custom-learning__grid">
          <button type="button" className="custom-card" disabled={busy} onClick={() => chooseSubject(ORIGINAL)}>
            <span className="custom-card__icon"><UiIcon name="upload" /></span>
            <span><strong>自分の教材で学ぶ <small>オリジナル</small></strong><span className="muted">学校のカリキュラムや教材をPDF・Markdown・Excelから。</span></span>
            <UiIcon name="arrow" />
          </button>
          <button type="button" className="custom-card" disabled={busy} onClick={() => chooseSubject(MCP)}>
            <span className="custom-card__icon"><UiIcon name="link" /></span>
            <span><strong>学習サービスとつなぐ <small>MCP連携</small></strong><span className="muted">連携先の教材を、AI先生の授業に。</span></span>
            <UiIcon name="arrow" />
          </button>
          </div>
        </div>
        <div className="learning-guide"><span className="learning-guide__label">学びの流れ</span><ol><li><span>01</span> 教科・単元を選ぶ</li><li><span>02</span> 先生と一緒に学ぶ</li><li><span>03</span> クイズで理解を確認</li></ol></div>
      </section>
      </>
    )
  }

  // ①'' MCP 連携 / ①' オリジナル: 最初に「新しく作る」か「保存した授業を見る」かを選ぶ
  if (subject === MCP || subject === ORIGINAL) {
    const isMcp = subject === MCP
    const label = isMcp ? 'MCP 連携の授業' : 'オリジナルの授業'
    const savedView = (
      <>
        <div className="picker__bar">
          <div className="picker__title">
            <div>
              <h1>保存した授業</h1>
              <p className="muted">お気に入りにした授業を選ぶと、もう一度始まります。</p>
            </div>
          </div>
          <button type="button" disabled={busy} onClick={() => setMode('choose')}>
            ← 戻る
          </button>
        </div>
        <SavedLessonList items={saved} available={savedAvailable} busy={busy} onOpen={(item) => onSubmit({ saved: item })} onRemove={onRemoveSaved} onReplaceVideo={onReplaceVideo} />
      </>
    )
    return (
      <section id="curriculum" ref={sectionRef} tabIndex={-1} className="card picker picker--detail" aria-label={label}>
        {mode === 'choose' && (
          <SourceChoice
            title={isMcp ? '学習サービスとつなぐ' : '自分の教材で学ぶ'}
            savedCount={saved.length}
            busy={busy}
            onBack={() => chooseSubject(null)}
            onNew={() => setMode('new')}
            onSaved={() => setMode('saved')}
          />
        )}
        {mode === 'saved' && savedView}
        {mode === 'new' &&
          (isMcp ? (
            <McpForm busy={busy} onBack={() => setMode('choose')} onSubmit={(mcp) => onSubmit({ mcp })} />
          ) : (
            <OriginalForm busy={busy} pdfSupported={pdfSupported} onBack={() => setMode('choose')} onSubmit={(original) => onSubmit({ original })} />
          ))}
      </section>
    )
  }

  // ② 単元を選ぶ
  const all = subjects ? unitsOf(subjects, subject) : []
  const counts = countByGrade(all)
  const needle = query.trim().toLowerCase()
  const shown = filterUnits(all, grade).filter((u) => !needle || `${u.title} ${u.summary}`.toLowerCase().includes(needle))
  const selected = all.find((u) => u.id === unitId) ?? null

  return (
    <section id="curriculum" ref={sectionRef} tabIndex={-1} className="card picker picker--detail" aria-label="授業の選択">
      <nav className="picker__breadcrumb" aria-label="現在の位置"><button type="button" disabled={busy} onClick={() => chooseSubject(null)}>教科を選ぶ</button><span aria-hidden="true">/</span><span>{subject}</span><span aria-hidden="true">/</span><strong>単元を選ぶ</strong></nav>
      <div className="picker__bar">
        <div className="picker__title">
          <span className="tile__icon">
            <SubjectIcon subject={subject} />
          </span>
          <div><h1>{subject}の、気になる単元を。</h1><p className="muted">学びたい単元を選んで、授業を始めましょう。</p></div>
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

      <div className="picker__search-wrap"><UiIcon name="search" /><input
        type="search"
        className="picker__search"
        placeholder={`単元をさがす（例: ${all[0]?.title ?? subject}）`}
        aria-label="単元をさがす"
        value={query}
        disabled={busy}
        onChange={(e) => setQuery(e.target.value)}
      /></div>

      <p className="picker__result-count" role="status">{shown.length} 件の単元{query && ` ・「${query}」の検索結果`}</p>
      {shown.length === 0 && <div className="empty-state"><UiIcon name="search" /><h3>ぴったりの単元が見つかりませんでした</h3><p className="muted">別のことばや学年で、もう一度探してみましょう。</p><button type="button" onClick={() => { setQuery(''); setGrade('すべて') }}>条件をリセット</button></div>}
      <ul className="units" aria-label="単元">
        {shown.map((u) => (
          <li key={u.id}>
            <button
              type="button"
              aria-pressed={u.id === selected?.id}
              className={'unit' + (u.id === selected?.id ? ' unit--on' : '')}
              disabled={busy}
              onClick={() => setUnitId(u.id)}
            >
              <span className="unit__meta"><span className="unit__grade">{u.grade}</span><span className="unit__format"><UiIcon name={u.media === 'video' ? 'play' : 'book'} />{u.media === 'video' ? '映像で学ぶ' : '資料で学ぶ'}</span></span>
              <span className="unit__title">{u.title}</span>
              <span className="muted unit__summary">{u.summary}</span>
            </button>
          </li>
        ))}
      </ul>

      <div className="picker__actions">
        <div className="picker__selection" aria-live="polite"><span className="muted">{selected ? 'この単元で学ぶ' : 'まず単元を選んでください'}</span>{selected && <strong>{selected.grade} ・ {selected.title} <span className="picker__selection-format">{selected.media === 'video' ? '映像の授業' : '資料の授業'}</span></strong>}</div>
        <div className="picker__buttons">
          <button
            type="button"
            className="picker__test"
            disabled={busy || !selected}
            title="授業を見ずに、この単元の確認テストに挑戦します"
            onClick={() => selected && onSubmit({ unitId: selected.id, purpose: 'unit_test' })}
          >
            テストだけ受ける{selected && describeRecord(history[selected.id]) && <small> （{describeRecord(history[selected.id])}）</small>}
          </button>
          <button type="button" className="primary" disabled={busy || !selected} onClick={() => selected && onSubmit({ unitId: selected.id })}>
            {busy ? '準備中…' : '授業を始める'} <UiIcon name="arrow" />
          </button>
        </div>
      </div>
    </section>
  )
}
