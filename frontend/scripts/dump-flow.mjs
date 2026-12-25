// 授業の状態機械(src/lessonFlow.ts の step)を総当たりで動かし、起きた遷移を JSON で標準出力に出す。
//   実行: node scripts/dump-flow.mjs   (Node 24 以降。TypeScript の型は Node がそのまま読み飛ばす)
//
// 意図: 状態遷移図を手で写すと、コードとずれる。本物の step() を幅優先で動かして、図と表の元にする。
// サーバーの状況は後戻りしない(台本ができたあとに「設計中」へ戻らない)ので、後戻りする組み合わせは除く。
import { initialFlowState, step } from '../src/lessonFlow.ts'

const lesson = { title: 't', intro: 'i', explanation: 'e', key_points: [], quiz: [], slides: [] }
const snapshot = (status, video_status, extra = {}) => ({
  type: 'snapshot',
  view: { id: 'x', status, video_status, lesson: null, video_url: null, message: 'm', references: [], sources: [], ...extra },
})
const EVENTS = {
  start: { type: 'start' },
  'snapshot:planning': snapshot('planning', 'pending'),
  'snapshot:script': snapshot('planned', 'generating', { lesson }), // 台本あり・映像待ち
  'snapshot:video_ready': snapshot('ready', 'ready', { lesson, video_url: '/v' }),
  'snapshot:no_video': snapshot('ready', 'skipped', { lesson }), // failed も step() では同じ扱い
  'snapshot:refused': snapshot('refused', 'pending'),
  'snapshot:failed': snapshot('failed', 'pending'),
  pollFailed: { type: 'pollFailed' },
  'speechEnded:intro': { type: 'speechEnded', speech: 'intro' },
  'speechEnded:explanation': { type: 'speechEnded', speech: 'explanation' },
  'speechEnded:other': { type: 'speechEnded', speech: 'videoReady' },
  videoEnded: { type: 'videoEnded' },
  openQuiz: { type: 'openQuiz' },
  quizClosed: { type: 'quizClosed' },
  quizFinished: { type: 'quizFinished', score: 1, total: 3 },
  reset: { type: 'reset' },
}

// 授業の無い画面(idle)と、終わりの状況(ready / refused / failed)のあとは、ポーリングが止まっているので届かない
const TERMINAL = ['ready', 'refused', 'failed']
function possible(state, event) {
  if (event.type !== 'snapshot' && event.type !== 'pollFailed') return true
  if (state.phase === 'idle' || state.pollStopped) return false
  // サーバーは、台本を渡したあとに「設計中」や「扱えない話題」へは変えない(lessons.py の _run)。「失敗」にはなりうる
  return !(event.type === 'snapshot' && state.view?.lesson && ['planning', 'refused'].includes(event.view.status))
}

const seen = new Set([JSON.stringify(initialFlowState)])
const queue = [{ ...initialFlowState }]
const table = {} // 段階 -> 出来事 -> 移った先の段階(複数ありうる)
while (queue.length) {
  const state = queue.shift()
  const row = (table[state.phase] ??= {})
  for (const [label, event] of Object.entries(EVENTS)) {
    if (!possible(state, event)) continue
    const next = { ...step(state, event).state }
    if (event.type === 'start' || event.type === 'reset') delete next.pollStopped
    else if (event.type === 'pollFailed' || (event.type === 'snapshot' && TERMINAL.includes(event.view.status))) next.pollStopped = true
    const cell = (row[label] ??= [])
    if (!cell.includes(next.phase)) cell.push(next.phase)
    const key = JSON.stringify(next)
    if (!seen.has(key)) {
      seen.add(key)
      queue.push(next)
    }
  }
}
console.log(JSON.stringify({ events: Object.keys(EVENTS), states: seen.size, table }))
