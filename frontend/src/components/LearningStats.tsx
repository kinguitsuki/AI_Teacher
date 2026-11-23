import { summarize, type UnitHistory } from '../testHistory'

interface Props {
  history: UnitHistory
  notebookCount: number // 間違いノートにたまっている問題の数
}

/** ホームの「学習の記録」。先生がいなくても自分で学べていることが、数字で見える。何も記録がなければ出さない。 */
export function LearningStats({ history, notebookCount }: Props) {
  const s = summarize(history)
  if (!s && notebookCount === 0) return null

  return (
    <section className="stats" aria-label="学習の記録">
      <h2>学習の記録</h2>
      <dl>
        {s && (
          <>
            <div>
              <dt>テストを受けた単元</dt>
              <dd>
                <strong>{s.units}</strong> 単元（{s.tries} 回）
              </dd>
            </div>
            <div>
              <dt>最高の正答率（平均）</dt>
              <dd>
                <strong>{s.bestPercent}</strong> %
              </dd>
            </div>
          </>
        )}
        <div>
          <dt>間違いノートの問題</dt>
          <dd>
            <strong>{notebookCount}</strong> 問{notebookCount > 0 && <small> ・ 補強授業で直せます</small>}
          </dd>
        </div>
      </dl>
    </section>
  )
}
