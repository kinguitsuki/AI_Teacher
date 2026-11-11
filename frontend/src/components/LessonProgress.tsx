import type { Phase } from '../lessonFlow'
import type { Media } from '../types'

interface Props {
  phase: Phase
  media: Media
}

/** 授業の進み具合。段階の名前と、各段階がどの phase に当たるか */
const STEPS: { label: string; phases: Phase[]; only?: Media }[] = [
  { label: '準備', phases: ['planning'] },
  { label: '導入', phases: ['intro'] },
  { label: '映像', phases: ['waiting_video', 'watching'], only: 'video' },
  { label: '解説', phases: ['explaining'] },
  { label: '質問', phases: ['qa'] },
  { label: 'クイズ', phases: ['quiz'] },
]

/** 授業が「いまどこか」を見せる帯。終わった段階にはチェック、いまの段階は強調する。 */
export function LessonProgress({ phase, media }: Props) {
  if (phase === 'idle' || phase === 'refused' || phase === 'failed') return null
  const steps = STEPS.filter((s) => !s.only || s.only === media)
  const current = phase === 'finished' ? steps.length : steps.findIndex((s) => s.phases.includes(phase))

  return (
    <ol className="progress" aria-label="授業の進み具合">
      {steps.map((s, i) => {
        const state = i < current ? 'done' : i === current ? 'now' : 'todo'
        return (
          <li key={s.label} className={'progress__step progress__step--' + state} aria-current={state === 'now' ? 'step' : undefined}>
            <span className="progress__dot" aria-hidden="true">
              {state === 'done' ? '✓' : i + 1}
            </span>
            <span className="progress__label">{s.label}</span>
          </li>
        )
      })}
    </ol>
  )
}
