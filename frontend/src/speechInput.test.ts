import { describe, expect, it } from 'vitest'
import {
  errorMessage,
  getRecognitionCtor,
  startListening,
  transcriptOf,
  type RecognitionEventLike,
  type RecognitionLike,
} from './speechInput'

const result = (transcript: string, isFinal: boolean) => ({ isFinal, length: 1, 0: { transcript } })
const event = (...results: ReturnType<typeof result>[]): RecognitionEventLike => ({ results })

class FakeRecognition implements RecognitionLike {
  static last: FakeRecognition
  lang = ''
  interimResults = false
  continuous = true
  maxAlternatives = 0
  onresult: RecognitionLike['onresult'] = null
  onerror: RecognitionLike['onerror'] = null
  onend: RecognitionLike['onend'] = null
  started = false
  stopped = false
  aborted = false
  constructor() {
    FakeRecognition.last = this
  }
  start() { this.started = true }
  stop() { this.stopped = true }
  abort() { this.aborted = true }
}

function listen() {
  const log = { interim: [] as string[], final: [] as string[], errors: [] as string[], ended: 0 }
  const stop = startListening(FakeRecognition, {
    onInterim: (t) => log.interim.push(t),
    onFinal: (t) => log.final.push(t),
    onError: (m) => log.errors.push(m),
    onEnd: () => log.ended++,
  })
  return { log, stop, rec: FakeRecognition.last }
}

describe('声の入力', () => {
  it('音声認識が無いブラウザでは null。あれば prefix 付きも見つける', () => {
    expect(getRecognitionCtor({})).toBeNull()
    expect(getRecognitionCtor({ webkitSpeechRecognition: FakeRecognition })).toBe(FakeRecognition)
  })

  it('確定した文字と途中の文字に分ける', () => {
    expect(transcriptOf(event(result('どうして', true), result('色が', false)))).toEqual({ final: 'どうして', interim: '色が' })
  })

  it('日本語・途中結果あり・1 回の発話で終える設定で始める', () => {
    const { rec } = listen()
    expect(rec).toMatchObject({ lang: 'ja-JP', interimResults: true, continuous: false, started: true })
  })

  it('途中の文字は表示用に渡し、確定したら 1 回だけ渡して止める', () => {
    const { log, rec } = listen()
    rec.onresult?.(event(result('どうし', false)))
    rec.onresult?.(event(result('どうして色が変わるの', true)))
    rec.onresult?.(event(result('どうして色が変わるの', true))) // 重複して届いても、二重に送らない
    expect(log.interim).toEqual(['どうし'])
    expect(log.final).toEqual(['どうして色が変わるの'])
    expect(rec.stopped).toBe(true)
  })

  it('長すぎる発話は、質問の最大長（300 字）に切る', () => {
    const { log, rec } = listen()
    rec.onresult?.(event(result('あ'.repeat(500), true)))
    expect(log.final[0]).toHaveLength(300)
  })

  it('エラーは、生徒向けの文言にする。話さなかっただけなら黙る', () => {
    const { log, rec } = listen()
    rec.onerror?.({ error: 'no-speech' })
    rec.onerror?.({ error: 'not-allowed' })
    expect(log.errors).toEqual([errorMessage('not-allowed')])
    expect(errorMessage('not-allowed')).toContain('許可')
    expect(errorMessage('something-else')).toContain('もう一度')
  })

  it('終わったことを通知する。途中でやめることもできる', () => {
    const { log, rec, stop } = listen()
    rec.onend?.()
    expect(log.ended).toBe(1)
    stop()
    expect(rec.aborted).toBe(true)
  })
})
