import { useRef, useState } from 'react'
import { ACCEPT_ATTRIBUTE, MINUTES, formatSize, slideCountFor, validateScenarioFile } from '../scenarioFile'
import type { Media, Purpose } from '../types'
import { MediaChoice } from './MediaChoice'
import { PurposeChoice } from './PurposeChoice'
import { SubjectIcon } from './SubjectIcon'

interface Props {
  busy: boolean
  onBack: () => void
  onSubmit: (original: { file: File; media: Media; minutes?: number; purpose: Purpose }) => void
}

/** オリジナルの授業。学校・教育機関が作った授業シナリオ（PDF・Markdown）を選ぶと、その流れどおりに授業を作る。 */
export function OriginalForm({ busy, onBack, onSubmit }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [media, setMedia] = useState<Media>('slides')
  const [purpose, setPurpose] = useState<Purpose>('lesson')
  const [minutes, setMinutes] = useState<number>(MINUTES.initial)
  const input = useRef<HTMLInputElement>(null)

  const choose = (next: File | undefined) => {
    if (!next) return
    const message = validateScenarioFile(next)
    setProblem(message)
    setFile(message ? null : next)
  }

  return (
    <>
      <div className="picker__bar">
        <div className="picker__title">
          <span className="tile__icon">
            <SubjectIcon subject="オリジナル" />
          </span>
          <h1>自分の教材で学ぶ</h1>
        </div>
        <button type="button" disabled={busy} onClick={onBack}>
          ← 教科を選びなおす
        </button>
      </div>

      <p className="muted">
        {purpose === 'lesson' ? (
          <>
            学校や教育機関で作った<strong>授業シナリオ</strong>（学習指導案など。PDF か Markdown）を選ぶと、
            先生がそのシナリオの流れどおりに授業をします。
          </>
        ) : (
          <>
            <strong>答案・テストの結果・間違えた問題</strong>（学校のテストをスキャンした PDF、学習サービスの間違いの一覧など。PDF か Markdown）を選ぶと、
            先生が読み取って弱点を分析し、{purpose === 'weakness' ? 'そこを補強する授業' : '弱点に合わせた対策テスト'}をつくります。
          </>
        )}
      </p>

      <div
        className={'dropzone' + (file ? ' dropzone--filled' : '')}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          if (!busy) choose(e.dataTransfer.files[0])
        }}
      >
        <input
          ref={input}
          id="scenario-file"
          type="file"
          accept={ACCEPT_ATTRIBUTE}
          disabled={busy}
          onChange={(e) => choose(e.target.files?.[0])}
        />
        <label htmlFor="scenario-file">
          {file ? (
            <>
              <strong>{file.name}</strong>
              <span className="muted"> （{formatSize(file.size)}）</span>
              <span className="dropzone__hint">別のファイルを選ぶ</span>
            </>
          ) : (
            <>
              <strong>{purpose === 'lesson' ? '授業シナリオのファイルを選ぶ' : '答案・間違えた問題のファイルを選ぶ'}</strong>
              <span className="dropzone__hint">PDF（.pdf）か Markdown（.md）、5MB まで。ここへドラッグしてもOK。写真は、PDF にして選んでください</span>
            </>
          )}
        </label>
      </div>
      {problem && (
        <p role="alert" className="notice notice--error">
          {problem}
        </p>
      )}

      <PurposeChoice purpose={purpose} disabled={busy} noun="ファイル" onChange={setPurpose} />
      <MediaChoice media={media} disabled={busy} onChange={setMedia} />

      <div className="length">
        <label htmlFor="lesson-minutes">
          授業の長さ: <strong>{minutes} 分</strong>
        </label>
        <input
          id="lesson-minutes"
          type="range"
          min={MINUTES.min}
          max={MINUTES.max}
          step={MINUTES.step}
          value={minutes}
          disabled={busy || media !== 'slides'}
          aria-valuetext={`${minutes} 分`}
          onChange={(e) => setMinutes(Number(e.target.value))}
        />
        <div className="length__scale" aria-hidden="true">
          <span>{MINUTES.min} 分</span>
          <span>{MINUTES.max} 分</span>
        </div>
        <p className="muted length__hint">
          {media === 'slides'
            ? `5 分刻みで、最大 ${MINUTES.max} 分まで。${minutes} 分の授業なら、スライドは約 ${slideCountFor(minutes)} 枚になります。シナリオに時間配分があれば、その比率を保ったまま、この長さに合わせます。`
            : '映像つきの授業は、映像の長さが決まっているため、授業の長さは指定できません（資料で進めるときだけ使えます）。'}
        </p>
      </div>

      <p className="muted picker__privacy">
        ファイルは保存されません（授業を作ったら、サーバーのメモリからも捨てます）。PDF の読み取りは Google の Gemini が行います。
        {purpose === 'lesson'
          ? '個人情報や、公開できない内容を含むシナリオは、送らないでください。'
          : '答案には、氏名・学校名・学籍番号が含まれることがあります。送る前に、その部分を隠す（消す・塗りつぶす）ことをおすすめします。分析では、個人を特定する情報は書き写さないよう指示していますが、読み取りは Google の Gemini が行うため、必ず確認してください。'}
      </p>

      <div className="picker__actions">
        <button type="button" className="primary" disabled={busy || !file} onClick={() => file && onSubmit({ file, media, minutes: media === 'slides' ? minutes : undefined, purpose })}>
          {busy ? '準備中…' : file ? 'このシナリオで授業を始める' : 'ファイルを選んでください'}
        </button>
      </div>
    </>
  )
}
