import type { Purpose } from '../types'

interface Props {
  purpose: Purpose
  disabled: boolean
  /** 弱点の補強・対策テストで、読み込ませるものの呼び方（オリジナル: ファイル / MCP 連携: 見つけた教材） */
  noun: string
  onChange: (purpose: Purpose) => void
}

const OPTIONS: { value: Purpose; title: string; text: (noun: string) => string }[] = [
  { value: 'lesson', title: '授業を受ける', text: (noun) => `${noun}の内容を、先生が授業します` },
  {
    value: 'weakness',
    title: '弱点を補強する授業',
    text: (noun) => `${noun}（答案・テストの結果・間違えた問題）から弱点を分析し、そこを補強する、その人だけの授業にします`,
  },
  {
    value: 'practice',
    title: '対策テスト',
    text: (noun) => `${noun}（答案・間違えた問題）の弱点に合わせた、新しい問題のテストを作ります（授業は短く、問題が中心）`,
  },
]

/** 授業の目的の選択。オリジナルの授業と MCP 連携の授業で共通。 */
export function PurposeChoice({ purpose, disabled, noun, onChange }: Props) {
  return (
    <fieldset className="media-choice" disabled={disabled}>
      <legend>目的</legend>
      {OPTIONS.map((o) => (
        <label key={o.value}>
          <input type="radio" name="purpose" checked={purpose === o.value} onChange={() => onChange(o.value)} />
          <span>
            <strong>{o.title}</strong>
            <span className="muted">{o.text(noun)}</span>
          </span>
        </label>
      ))}
    </fieldset>
  )
}
