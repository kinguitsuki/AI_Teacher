import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { EnvId, EnvironmentInfo } from '../types'

interface Props {
  value: EnvId
  disabled: boolean
  onChange: (env: EnvId) => void
}

/**
 * 授業を作る環境の切り替え。トップページだけに置く（授業の画面には出さない）。
 *   ローカル: この PC のモデル（無料）。デモ: Gemini などを使う、本番前のデモ。
 * 使えない環境（Ollama が起動していないなど）は選べず、理由を出す。
 */
export function EnvSwitch({ value, disabled, onChange }: Props) {
  const [envs, setEnvs] = useState<EnvironmentInfo[] | null>(null)

  const refresh = useCallback(() => {
    api
      .getEnvironments()
      .then(setEnvs)
      .catch(() => setEnvs(null))
  }, [])

  // 画面を開いたとき・ほかのウィンドウ（Ollama の起動など）から戻ったときに、使えるかを確かめ直す
  useEffect(() => {
    refresh()
    window.addEventListener('focus', refresh)
    return () => window.removeEventListener('focus', refresh)
  }, [refresh])

  // 使えない環境が選ばれたままのときは、使える環境へ寄せる（授業を作れない状態にしない）
  useEffect(() => {
    const current = envs?.find((e) => e.id === value)
    if (envs && (!current || !current.available)) {
      const fallback = envs.find((e) => e.available)
      if (fallback) onChange(fallback.id)
    }
  }, [envs, value, onChange])

  if (!envs || envs.length < 2) return null // 選べる環境が 1 つなら、切り替えは出さない

  return (
    <div className="envswitch" role="radiogroup" aria-label="授業を作る環境">
      <span className="envswitch__label">環境</span>
      <div className="envswitch__options">
        {envs.map((env) => {
          const on = env.id === value
          return (
            <button
              key={env.id}
              type="button"
              role="radio"
              aria-checked={on}
              className={'envswitch__option' + (on ? ' envswitch__option--on' : '')}
              disabled={disabled || !env.available}
              title={env.note ?? env.description}
              onClick={() => onChange(env.id)}
            >
              {env.label}
            </button>
          )
        })}
      </div>
      <p className="envswitch__note muted" role="status">
        {envs.find((e) => e.id === value)?.description}
        {envs.filter((e) => !e.available && e.note).map((e) => (
          <span key={e.id} className="envswitch__warn">
            {' '}
            {e.label}は使えません: {e.note}
          </span>
        ))}
      </p>
    </div>
  )
}
