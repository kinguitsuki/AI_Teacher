import type { Phase } from '../lessonFlow'
import type { LessonView, Source } from '../types'

// 出典リンクは http(s) のものだけを表示する（javascript: などのスキームを描画しない）
const isSafeUrl = (source: Source) => /^https?:\/\//i.test(source.url)

const SHOW_NOTES: Phase[] = ['explaining', 'qa', 'quiz', 'finished']

/** 授業のあとに残るノート（要点と、先生が調べた出典）。 */
export function LessonNotes({ view, phase }: { view: LessonView | null; phase: Phase }) {
  const lesson = view?.lesson
  if (!view || !lesson || !SHOW_NOTES.includes(phase)) return null
  const sources = view.sources.filter(isSafeUrl)

  return (
    <section className="card notes" aria-label="授業ノート">
      <h2>今日のポイント</h2>
      {view.demo_local_ai ? (
        <p className="notice">この授業と会話はローカルAIが担当しています。先生は設定した写真で表示できます。映像はデモ用のサンプルです。</p>
      ) : view.mock && <p className="notice">サンプル授業です。ローカルAIを起動すると、デモでも授業と会話を生成できます。</p>}
      <ul>
        {lesson.key_points.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
      {view.references.length > 0 && (
        <p className="muted">この授業は、教材「{view.references.join('」「')}」をもとに作りました。</p>
      )}
      {sources.length > 0 && (
        <details>
          <summary>先生が調べた出典（{sources.length} 件）</summary>
          <ul>
            {sources.map((source) => (
              <li key={source.url}>
                <a href={source.url} target="_blank" rel="noopener noreferrer">
                  {source.title}
                </a>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
