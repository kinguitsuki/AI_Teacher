import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api'
import type { McpConnector, McpItem, Media, Purpose } from '../types'
import { MediaChoice } from './MediaChoice'
import { PurposeChoice } from './PurposeChoice'
import { SubjectIcon } from './SubjectIcon'

const MAX_QUERY = 60 // サーバーの上限と同じ

interface Props {
  busy: boolean
  onBack: () => void
  onSubmit: (mcp: { itemId: string; media: Media; purpose: Purpose }) => void
}

/**
 * MCP 連携の授業。運営者が設定した学習サービス（複数）から 1 つ選び、キーワードで教材を検索し、
 * 見つかった教材を選ぶと、その内容をもとに授業を作る。教材の本文は画面へは来ない（サーバーが預かる）。
 */
export function McpForm({ busy, onBack, onSubmit }: Props) {
  const [connectors, setConnectors] = useState<McpConnector[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [connectorId, setConnectorId] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [items, setItems] = useState<McpItem[] | null>(null) // null = まだ検索していない
  const [itemId, setItemId] = useState<string | null>(null)
  const [searching, setSearching] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [media, setMedia] = useState<Media>('slides')
  const [purpose, setPurpose] = useState<Purpose>('lesson')

  const load = () => {
    setLoadFailed(false)
    api
      .getMcpConnectors()
      .then(setConnectors)
      .catch(() => setLoadFailed(true))
  }
  useEffect(load, [])

  // いま行っている検索。連携先を変えたら中断し、遅れて届いた前の連携先の結果を、いまの一覧に混ぜない
  const activeSearch = useRef<AbortController | null>(null)
  useEffect(() => () => activeSearch.current?.abort(), [])

  const chooseConnector = (id: string) => {
    activeSearch.current?.abort()
    activeSearch.current = null
    setSearching(false)
    setConnectorId(id)
    setItems(null)
    setItemId(null)
    setProblem(null)
  }

  const search = async (event: React.FormEvent) => {
    event.preventDefault()
    const text = query.trim()
    if (!connectorId || !text || searching) return
    const current = new AbortController()
    activeSearch.current = current
    setSearching(true)
    setProblem(null)
    setItemId(null)
    try {
      const { items: found } = await api.searchMcp(connectorId, text, current.signal)
      if (current.signal.aborted) return
      setItems(found)
    } catch (e) {
      if (current.signal.aborted) return
      setItems(null)
      setProblem(e instanceof ApiError ? e.message : '検索に失敗しました。もう一度お試しください。')
    } finally {
      if (!current.signal.aborted) setSearching(false)
    }
  }

  const selected = items?.find((i) => i.id === itemId) ?? null
  const connector = connectors?.find((c) => c.id === connectorId) ?? null

  return (
    <>
      <div className="picker__bar">
        <div className="picker__title">
          <span className="tile__icon">
            <SubjectIcon subject="MCP連携" />
          </span>
          <h1>学習サービスとつなぐ</h1>
        </div>
        <button type="button" disabled={busy} onClick={onBack}>
          ← 教科を選びなおす
        </button>
      </div>

      <p className="muted">
        つながっている<strong>学習サービス</strong>の教材を検索して、その内容をもとに先生が授業をします。
      </p>

      {loadFailed && (
        <p role="alert" className="notice notice--error">
          連携先の一覧を読み込めませんでした。{' '}
          <button type="button" onClick={load}>
            もう一度読み込む
          </button>
        </p>
      )}
      {!connectors && !loadFailed && <p className="muted">読み込み中…</p>}
      {connectors?.length === 0 && (
        <p className="notice">連携できる学習サービスは、まだ設定されていません。管理者が設定ファイルで追加します。</p>
      )}

      {connectors && connectors.length > 0 && (
        <>
          <ul className="units" aria-label="連携先の学習サービス">
            {connectors.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  aria-pressed={c.id === connectorId}
                  className={'unit' + (c.id === connectorId ? ' unit--on' : '')}
                  disabled={busy}
                  onClick={() => chooseConnector(c.id)}
                >
                  <span className="unit__title">{c.name}</span>
                  <span className="muted unit__summary">{c.description}</span>
                </button>
              </li>
            ))}
          </ul>

          {connector && (
            <form className="mcp-search" onSubmit={search}>
              <label htmlFor="mcp-query">「{connector.name}」で教材をさがす</label>
              <div className="mcp-search__row">
                <input
                  id="mcp-query"
                  type="text"
                  value={query}
                  maxLength={MAX_QUERY}
                  placeholder="例: 光合成、三平方の定理、雇用"
                  disabled={busy || searching}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <button type="submit" disabled={busy || searching || !query.trim()}>
                  {searching ? '検索中…' : '検索'}
                </button>
              </div>
            </form>
          )}

          {problem && (
            <p role="alert" className="notice notice--error">
              {problem}
            </p>
          )}

          {items && items.length === 0 && <p className="muted">その言葉に合う教材は見つかりませんでした。別の言葉で試してください。</p>}
          {items && items.length > 0 && (
            <ul className="units" aria-label="見つかった教材">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-pressed={item.id === itemId}
                    className={'unit' + (item.id === itemId ? ' unit--on' : '')}
                    disabled={busy}
                    onClick={() => setItemId(item.id)}
                  >
                    <span className="unit__title">{item.title}</span>
                    <span className="muted unit__summary">{item.summary}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <PurposeChoice purpose={purpose} disabled={busy} noun="見つけた教材" onChange={setPurpose} />
          <MediaChoice media={media} disabled={busy} onChange={setMedia} />

          <p className="muted picker__privacy">
            検索の言葉は、選んだ学習サービスへ送られます。見つかった教材の文章は、授業を作るために Google の Gemini が読みます。
            個人情報は、入力しないでください。
          </p>

          <div className="picker__actions">
            <button type="button" className="primary" disabled={busy || !selected} onClick={() => selected && onSubmit({ itemId: selected.id, media, purpose })}>
              {busy ? '準備中…' : selected ? `「${selected.title}」で授業を始める` : '教材を選んでください'}
            </button>
          </div>
        </>
      )}
    </>
  )
}
