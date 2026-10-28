import { useState } from 'react'
import type { Grade } from '../types'

const GRADES: Grade[] = ['小学生', '中学生', '高校生']
const EXAMPLES = ['炎色反応', '関ヶ原の戦い', '光合成', '火山の噴火', '産業革命']

interface Props {
  busy: boolean
  onSubmit: (topic: string, grade: Grade) => void
}

export function TopicForm({ busy, onSubmit }: Props) {
  const [topic, setTopic] = useState('')
  const [grade, setGrade] = useState<Grade>('中学生')

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    if (topic.trim().length >= 2) onSubmit(topic.trim(), grade)
  }

  return (
    <form className="card topic-form" onSubmit={submit}>
      <label htmlFor="topic">学びたいテーマ</label>
      <div className="topic-form__row">
        <input
          id="topic"
          value={topic}
          maxLength={200}
          placeholder="例: 炎色反応の実験を見たい"
          onChange={(e) => setTopic(e.target.value)}
          disabled={busy}
        />
        <select aria-label="学年" value={grade} onChange={(e) => setGrade(e.target.value as Grade)} disabled={busy}>
          {GRADES.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
        <button type="submit" className="primary" disabled={busy || topic.trim().length < 2}>
          {busy ? '準備中…' : '授業を始める'}
        </button>
      </div>
      <div className="chips" aria-label="テーマの例">
        {EXAMPLES.map((example) => (
          <button key={example} type="button" className="chip" disabled={busy} onClick={() => setTopic(example)}>
            {example}
          </button>
        ))}
      </div>
    </form>
  )
}
