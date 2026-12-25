import { beforeEach, describe, expect, it, vi } from 'vitest'

const speech = vi.fn()
vi.mock('./api', () => {
  class ApiError extends Error {
    readonly status: number
    constructor(status: number, message: string) {
      super(message)
      this.status = status
    }
  }
  return { ApiError, api: { speech: (...args: unknown[]) => speech(...args) }, getRuntimeMode: () => 'production' }
})

import { ApiError } from './api'
import { cancelSpeech, prefetchSpeech, speakTeacher } from './speech'

describe('先生の声（API）', () => {
  // 404 のあとは API を呼ばなくなるので、404 のテストより先に置く
  it('話を止めると、先に取っている声の通信も中断する', async () => {
    const signals: AbortSignal[] = []
    speech.mockImplementation((_text: string, signal: AbortSignal) => {
      signals.push(signal)
      return new Promise((_resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason)))
    })
    prefetchSpeech('一つ目。')
    prefetchSpeech('二つ目。')
    const done = speakTeacher('一つ目。') // 先に取っている途中のものを使う
    cancelSpeech()
    await done
    expect(speech).toHaveBeenCalledTimes(2)
    expect(signals.map((s) => s.aborted)).toEqual([true, true])
  })

  beforeEach(() => {
    speech.mockReset()
    cancelSpeech()
  })

  it('API が 404（モック・無効）のときは、ブラウザの読み上げに戻り、以降は API を呼ばない', async () => {
    speech.mockRejectedValue(new ApiError(404, '音声合成は設定されていません'))

    await speakTeacher('こんにちは。')
    await speakTeacher('つぎの文です。')

    expect(speech).toHaveBeenCalledTimes(1)
  })

  it('話を止めると、待っている最中の声は再生されず、すぐ終わる', async () => {
    let release: (blob: Blob) => void = () => {}
    speech.mockImplementation(() => new Promise<Blob>((resolve) => (release = resolve)))
    // キャンセルのあと、完了待ちが宙に浮かない（授業の進行が止まらない）ことを確かめる
    const done = speakTeacher('長い説明です。')
    cancelSpeech()
    release(new Blob(['RIFF'], { type: 'audio/wav' }))
    await expect(done).resolves.toBeUndefined()
  })
})
