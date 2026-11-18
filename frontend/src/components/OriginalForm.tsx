import { useRef, useState } from 'react'
import { ACCEPT_ATTRIBUTE, ACCEPT_LOCAL_ATTRIBUTE, MINUTES, formatSize, slideCountFor, validateScenarioFile } from '../scenarioFile'
import type { Media, Purpose } from '../types'
import { MediaChoice } from './MediaChoice'
import { PurposeChoice } from './PurposeChoice'
import { SubjectIcon } from './SubjectIcon'

interface Props {
  busy: boolean
  pdfSupported: boolean
  onBack: () => void
  onSubmit: (original: { file: File; media: Media; minutes?: number; purpose: Purpose; focus?: string }) => void
}

/** オリジナルの授業。学校のシナリオやカリキュラムから、指定した単元の授業を作る。 */
export function OriginalForm({ busy, pdfSupported, onBack, onSubmit }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [media, setMedia] = useState<Media>('slides')
  const [purpose, setPurpose] = useState<Purpose>('lesson')
  const [minutes, setMinutes] = useState<number>(MINUTES.initial)
  const [focus, setFocus] = useState('')
  const input = useRef<HTMLInputElement>(null)

  const choose = (next: File | undefined) => {
    if (!next) return
    const message = validateScenarioFile(next)
    setProblem(message)
    setFile(message ? null : next)
    if (next.name.toLowerCase().endsWith('.xlsx')) setPurpose('lesson')
  }

  const excel = !!file?.name.toLowerCase().endsWith('.xlsx')
  const unsupportedPdf = !!file?.name.toLowerCase().endsWith('.pdf') && !pdfSupported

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
            学校のカリキュラムや授業シナリオ（{pdfSupported ? 'PDF・' : ''}Markdown・Excel）を取り込みます。
            複数単元がある場合は今回学ぶ単元を指定すると、その内容をもとに授業を考えます。
          </>
        ) : (
          <>
            <strong>答案・テストの結果・間違えた問題</strong>（{pdfSupported ? '学校のテストをスキャンしたPDFや、' : ''}学習サービスの間違いの一覧など。{pdfSupported ? 'PDFか' : ''}Markdown）を選ぶと、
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
          accept={pdfSupported ? ACCEPT_ATTRIBUTE : ACCEPT_LOCAL_ATTRIBUTE}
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
              <span className="dropzone__hint">{pdfSupported ? 'PDF（.pdf）・' : ''}Markdown（.md）・Excel（.xlsx）、5MB まで。ここへドラッグしてもOK。</span>
            </>
          )}
        </label>
      </div>
      {problem && (
        <p role="alert" className="notice notice--error">
          {problem}
        </p>
      )}
      {unsupportedPdf && <p role="alert" className="notice notice--error">この環境ではPDFを読み取れません。Markdown（.md）かExcel（.xlsx）を選ぶか、本番環境のサーバーAIに切り替えてください。</p>}

      {purpose === 'lesson' && (
        <div className="scenario-focus">
          <label htmlFor="scenario-focus"><strong>今回学ぶ単元・テーマ</strong> <span className="muted">{excel ? '（Excelでは必須）' : '（複数単元の資料では入力）'}</span></label>
          <input id="scenario-focus" type="text" maxLength={80} value={focus} disabled={busy} placeholder="例: 中学2年 数学 一次関数" onChange={(e) => setFocus(e.target.value)} />
          <p className="muted">Excelの表は文字と数値を読み取ります。図や書式は使えず、数式の再計算もしません。</p>
        </div>
      )}

      {excel ? <p className="muted">Excelのカリキュラムは「授業を受ける」で利用します。答案やテスト結果は{pdfSupported ? 'PDFか' : ''}Markdownを選んでください。</p> : <PurposeChoice purpose={purpose} disabled={busy} noun="ファイル" onChange={setPurpose} />}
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
        ファイルは保存されません（授業を作ったら、サーバーのメモリからも捨てます）。{pdfSupported ? 'PDFの読み取りはGoogleのGeminiが行います。' : 'この環境ではPDFを読み取れません。'}Excelはサーバーで文字を取り出してから授業に利用します。
        {purpose === 'lesson'
          ? '個人情報や、公開できない内容を含むシナリオは、送らないでください。'
          : `答案には、氏名・学校名・学籍番号が含まれることがあります。送る前に、その部分を隠す（消す・塗りつぶす）ことをおすすめします。分析では個人を特定する情報を書き写さないよう指示していますが、${pdfSupported ? 'PDFの読み取りにはGoogleのGeminiを使います。' : 'Markdownの文章を授業に利用します。'}結果は必ず確認してください。`}
      </p>

      <div className="picker__actions">
        <button type="button" className="primary" disabled={busy || !file || unsupportedPdf || (excel && !focus.trim())} onClick={() => file && !unsupportedPdf && onSubmit({ file, media, minutes: media === 'slides' ? minutes : undefined, purpose, focus: purpose === 'lesson' ? focus.trim() : undefined })}>
          {busy ? '準備中…' : file ? 'この資料で授業を始める' : 'ファイルを選んでください'}
        </button>
      </div>
    </>
  )
}
