import { useRef, useState } from 'react'
import { ACCEPT_ATTRIBUTE, formatSize, validateScenarioFile } from '../scenarioFile'
import type { Media } from '../types'
import { SubjectIcon } from './SubjectIcon'

interface Props {
  busy: boolean
  onBack: () => void
  onSubmit: (original: { file: File; media: Media }) => void
}

/** オリジナルの授業。学校・教育機関が作った授業シナリオ（PDF・テキスト）を選ぶと、その流れどおりに授業を作る。 */
export function OriginalForm({ busy, onBack, onSubmit }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [media, setMedia] = useState<Media>('slides')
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
          <h2>オリジナルの授業</h2>
        </div>
        <button type="button" disabled={busy} onClick={onBack}>
          ← 教科を選びなおす
        </button>
      </div>

      <p className="muted">
        学校や教育機関で作った<strong>授業シナリオ</strong>（学習指導案など。PDF・写真やスキャンの画像・テキスト）を選ぶと、
        先生がそのシナリオの流れどおりに授業をします。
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
              <strong>授業シナリオのファイルを選ぶ</strong>
              <span className="dropzone__hint">PDF・画像（PNG / JPEG / WebP）・.txt・.md（5MB まで）。ここへドラッグしてもOK</span>
            </>
          )}
        </label>
      </div>
      {problem && (
        <p role="alert" className="notice notice--error">
          {problem}
        </p>
      )}

      <fieldset className="media-choice" disabled={busy}>
        <legend>授業の進め方</legend>
        <label>
          <input type="radio" name="media" checked={media === 'slides'} onChange={() => setMedia('slides')} />
          <span>
            <strong>資料（スライド）で進める</strong>
            <span className="muted">先生がスライドを説明します。映像は作りません（おすすめ・費用がかかりません）</span>
          </span>
        </label>
        <label>
          <input type="radio" name="media" checked={media === 'video'} onChange={() => setMedia('video')} />
          <span>
            <strong>映像つきで進める</strong>
            <span className="muted">授業の映像を作ります。時間と費用がかかります</span>
          </span>
        </label>
      </fieldset>

      <p className="muted picker__privacy">
        ファイルは保存されません（授業を作ったら、サーバーのメモリからも捨てます）。PDF・画像の読み取りは Google の Gemini が行います。
        個人情報や、公開できない内容を含むシナリオは、送らないでください。
      </p>

      <div className="picker__actions">
        <button type="button" className="primary" disabled={busy || !file} onClick={() => file && onSubmit({ file, media })}>
          {busy ? '準備中…' : file ? 'このシナリオで授業を始める' : 'ファイルを選んでください'}
        </button>
      </div>
    </>
  )
}
