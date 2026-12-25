import { useCallback, useEffect, useRef, useState } from 'react'
import { AdminError, adminApi, type AdminTarget, type AdminUnit } from '../adminApi'
import type { Lesson } from '../types'

const TOKEN_KEY = 'ai-teacher-admin-token'
const POLL_MS = 4000

const TARGETS: { id: AdminTarget; label: string; costly: boolean }[] = [
  { id: 'lesson', label: '台本', costly: false },
  { id: 'video', label: '映像', costly: true },
  { id: 'teacher_video', label: '先生の映像', costly: true },
  { id: 'speech', label: '音声', costly: false },
]
const KIND_LABEL: Record<AdminTarget, string> = Object.fromEntries(TARGETS.map((t) => [t.id, t.label])) as Record<AdminTarget, string>
const COST_NOTE = 'Omni の料金がかかります'

function loadToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}
function saveToken(token: string): void {
  try {
    sessionStorage.setItem(TOKEN_KEY, token)
  } catch {
    // 保存できなくても、画面は使える
  }
}

const errorText = (e: unknown) => (e instanceof AdminError ? e.message : '管理 API に接続できませんでした')

/** 運営者向けの管理画面。単元ごとに、台本・映像・先生の映像・音声を作る／作り直す／削除する。 */
export function AdminPanel({ onClose }: { onClose: () => void }) {
  const [token, setToken] = useState(loadToken)
  const [units, setUnits] = useState<AdminUnit[] | null>(null)
  // 操作の失敗と、一覧の更新の失敗は分ける。操作のあとの更新が成功しても、操作のエラーを消さないため
  const [actionError, setActionError] = useState<string | null>(null)
  const [refreshError, setRefreshError] = useState<string | null>(null)
  const [selected, setSelected] = useState<Record<string, AdminTarget[]>>({})
  const [lesson, setLesson] = useState<{ title: string; data: Lesson } | null>(null)
  const [preview, setPreview] = useState<{ title: string; src: string } | null>(null)
  const alive = useRef(true)
  const refreshSeq = useRef(0) // 更新が重なったとき、最後に始めたものだけを反映する
  const tokenRef = useRef(token)
  tokenRef.current = token

  const refresh = useCallback(async () => {
    if (!tokenRef.current) return
    const seq = ++refreshSeq.current
    const stale = () => !alive.current || seq !== refreshSeq.current
    try {
      const list = await adminApi.units(tokenRef.current)
      if (stale()) return
      setUnits(list)
      setRefreshError(null)
    } catch (e) {
      if (stale()) return
      setRefreshError(errorText(e)) // 前に取れた一覧は残す（一時的な失敗で、画面を空にしない）
    }
  }, [])

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  // 作成中の単元があるあいだだけ、数秒おきに一覧を更新する（画面を閉じたら止まる）
  const anyBusy = !!units?.some((u) => u.busy)
  useEffect(() => {
    if (!anyBusy) return
    const timer = window.setInterval(() => void refresh(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [anyBusy, refresh])

  useEffect(() => {
    if (token) void refresh()
    // 初回表示で、保存してあるトークンがあれば、一覧を取る
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 映像のプレビューは Blob の URL。閉じるときに解放する
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.src) }, [preview])

  const connect = () => {
    saveToken(token)
    void refresh()
  }

  const run = async (action: () => Promise<void>) => {
    setActionError(null)
    try {
      await action()
    } catch (e) {
      setActionError(errorText(e))
    }
    await refresh()
  }

  const toggle = (id: string, target: AdminTarget) =>
    setSelected((s) => {
      const now = s[id] ?? []
      return { ...s, [id]: now.includes(target) ? now.filter((t) => t !== target) : [...now, target] }
    })

  const generate = (unit: AdminUnit, targets: AdminTarget[], force: boolean) => {
    if (targets.length === 0) return
    const names = targets.map((t) => KIND_LABEL[t]).join('・')
    const costly = targets.some((t) => TARGETS.find((x) => x.id === t)?.costly)
    const message = `「${unit.title}」の ${names} を${force ? '作り直します（いまあるものは置き換わります）' : '作ります'}。` + (costly ? `\n\n${COST_NOTE}。よろしいですか？` : '\n\nよろしいですか？')
    if (!window.confirm(message)) return
    void run(() => adminApi.generate(token, unit.id, targets, force))
  }

  const remove = (unit: AdminUnit, kind: AdminTarget) => {
    if (!window.confirm(`「${unit.title}」の ${KIND_LABEL[kind]} を削除します。よろしいですか？`)) return
    void run(() => adminApi.remove(token, unit.id, kind))
  }

  const showLesson = async (unit: AdminUnit) => {
    setActionError(null)
    try {
      setLesson({ title: unit.title, data: await adminApi.lesson(token, unit.id) })
    } catch (e) {
      setActionError(errorText(e))
    }
  }

  const showVideo = async (unit: AdminUnit, kind: 'video' | 'teacher-video') => {
    setActionError(null)
    try {
      const blob = await adminApi.video(token, unit.id, kind)
      setPreview({ title: `${unit.title}（${kind === 'video' ? '映像' : '先生の映像'}）`, src: URL.createObjectURL(blob) })
    } catch (e) {
      setActionError(errorText(e))
    }
  }

  return (
    <section className="admin" aria-label="管理画面">
      <header className="admin__header">
        <div>
          <h1>管理画面</h1>
          <p className="muted">授業の台本・映像・先生の映像・音声を、単元ごとに作って保存しておきます。保存したものは、必要がない限り作り直しません。</p>
        </div>
        <button type="button" onClick={onClose}>授業にもどる</button>
      </header>

      <form
        className="admin__token"
        onSubmit={(e) => {
          e.preventDefault()
          connect()
        }}
      >
        <label htmlFor="admin-token">管理トークン</label>
        <input id="admin-token" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="サーバーの ADMIN_TOKEN" />
        <button type="submit" className="primary" disabled={!token}>接続</button>
        <button type="button" onClick={() => void refresh()} disabled={!token}>更新</button>
      </form>

      {actionError && <p className="admin__error" role="alert">{actionError}</p>}
      {refreshError && (
        <p className="admin__error" role="alert">
          {refreshError}
          {units && '（一覧は、前に取得したものを表示しています）'}
        </p>
      )}
      {!units && !refreshError && <p className="muted">トークンを入れて「接続」を押すと、単元の一覧が出ます。</p>}

      {units && (
        <ul className="admin__list">
          {units.map((u) => {
            const picked = selected[u.id] ?? []
            return (
              <li key={u.id} className="admin__unit">
                <div className="admin__unit-head">
                  <div>
                    <span className="admin__tag">{u.subject}・{u.grade}</span>
                    <strong>{u.title}</strong>
                    <span className="admin__tag">{u.media === 'video' ? '映像の授業' : '資料の授業'}</span>
                  </div>
                  {u.busy && <span className="badge badge--wait"><span className="spinner" aria-hidden="true" /> 作成中…</span>}
                </div>

                <dl className="admin__status">
                  <div><dt>台本</dt><dd className={u.lesson ? 'is-on' : ''}>{u.lesson ? '保存済み' : 'なし'}</dd></div>
                  <div><dt>映像</dt><dd className={u.video ? 'is-on' : ''}>{u.video === null ? '対象外' : u.video ? '保存済み' : 'なし'}</dd></div>
                  <div><dt>先生の映像</dt><dd className={u.teacher_video ? 'is-on' : ''}>{u.teacher_video ? '保存済み' : 'なし'}</dd></div>
                  <div><dt>音声</dt><dd className={u.speech_total > 0 && u.speech_done >= u.speech_total ? 'is-on' : ''}>{u.speech_done} / {u.speech_total}</dd></div>
                </dl>
                {u.message && <p className="muted admin__message">{u.message}</p>}

                <div className="admin__actions">
                  <fieldset disabled={u.busy}>
                    <legend>作るもの</legend>
                    {TARGETS.filter((t) => !(t.id === 'video' && u.video === null)).map((t) => (
                      <label key={t.id}>
                        <input type="checkbox" checked={picked.includes(t.id)} onChange={() => toggle(u.id, t.id)} />
                        {t.label}{t.costly && <span className="admin__cost" title={COST_NOTE}> ¥</span>}
                      </label>
                    ))}
                  </fieldset>
                  <button type="button" className="primary" disabled={u.busy || picked.length === 0} onClick={() => generate(u, picked, false)}>作る</button>
                  <button type="button" disabled={u.busy || picked.length === 0} onClick={() => generate(u, picked, true)}>作り直す</button>
                </div>
                {picked.some((t) => TARGETS.find((x) => x.id === t)?.costly) && <p className="admin__cost-note">{COST_NOTE}。</p>}

                <div className="admin__tools">
                  <button type="button" disabled={!u.lesson} onClick={() => void showLesson(u)}>台本を見る</button>
                  <button type="button" disabled={!u.video} onClick={() => void showVideo(u, 'video')}>映像を見る</button>
                  <button type="button" disabled={!u.teacher_video} onClick={() => void showVideo(u, 'teacher-video')}>先生の映像を見る</button>
                  <details className="admin__delete">
                    <summary>削除</summary>
                    <div>
                      {TARGETS.map((t) => (
                        <button key={t.id} type="button" disabled={u.busy} onClick={() => remove(u, t.id)}>{t.label}を削除</button>
                      ))}
                    </div>
                  </details>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {lesson && (
        <dialog className="admin__dialog" open aria-label="台本">
          <header className="quiz-dialog__header">
            <h2>{lesson.title}の台本</h2>
            <button type="button" className="quiz-dialog__close" aria-label="閉じる" onClick={() => setLesson(null)}>×</button>
          </header>
          <div className="admin__dialog-body">
            <h3>導入</h3><p>{lesson.data.intro}</p>
            <h3>解説</h3><p>{lesson.data.explanation}</p>
            {lesson.data.key_points.length > 0 && (<><h3>要点</h3><ul>{lesson.data.key_points.map((p, i) => <li key={i}>{p}</li>)}</ul></>)}
            {lesson.data.slides.length > 0 && (
              <>
                <h3>スライド</h3>
                <ol>{lesson.data.slides.map((s, i) => (
                  <li key={i}><strong>{s.title}</strong><ul>{s.points.map((p, j) => <li key={j}>{p}</li>)}</ul><p className="muted">{s.narration}</p></li>
                ))}</ol>
              </>
            )}
            {lesson.data.quiz.length > 0 && (
              <>
                <h3>クイズ</h3>
                <ol>{lesson.data.quiz.map((q, i) => (
                  <li key={i}>{q.question}<ul>{q.choices.map((c, j) => <li key={j}>{j === q.answer_index ? '◎ ' : ''}{c}</li>)}</ul><p className="muted">{q.explanation}</p></li>
                ))}</ol>
              </>
            )}
            {lesson.data.video_prompt_en && (<><h3>映像の台本（英語）</h3><p className="muted">{lesson.data.video_prompt_en}</p></>)}
          </div>
        </dialog>
      )}

      {preview && (
        <dialog className="admin__dialog" open aria-label="映像のプレビュー">
          <header className="quiz-dialog__header">
            <h2>{preview.title}</h2>
            <button type="button" className="quiz-dialog__close" aria-label="閉じる" onClick={() => setPreview(null)}>×</button>
          </header>
          <video className="admin__video" src={preview.src} controls autoPlay playsInline />
        </dialog>
      )}
    </section>
  )
}
