import { describe, expect, it } from 'vitest'
import { LessonSession } from './lessonSession'

const settled = async (p: Promise<void>) => {
  let done = false
  void p.then(() => (done = true))
  for (let i = 0; i < 10; i++) await Promise.resolve()
  return done
}

describe('LessonSession', () => {
  it('hold がなければ、すぐ進める', async () => {
    expect(await settled(new LessonSession().advanceReady())).toBe(true)
  })

  it('待っている間に新しく取られた hold も待つ', async () => {
    const session = new LessonSession()
    const first = session.hold()
    const ready = session.advanceReady()
    const second = session.hold()
    first()
    expect(await settled(ready)).toBe(false)
    second()
    expect(await settled(ready)).toBe(true)
  })

  it('終えると、通信が中断され、待っている側も解放される', async () => {
    const session = new LessonSession()
    session.hold()
    const ready = session.advanceReady()
    session.end()
    expect(session.signal.aborted).toBe(true)
    expect(session.ended).toBe(true)
    expect(await settled(ready)).toBe(true)
  })
})
