import { describe, expect, it } from 'vitest'
import { splitForSpeech } from './speech'

describe('splitForSpeech', () => {
  it('短い文は 1 つにまとめる', () => {
    expect(splitForSpeech('こんにちは。今日は理科です。')).toEqual(['こんにちは。今日は理科です。'])
  })

  it('長いときは文の区切りで分け、各塊は上限を超えない', () => {
    const text = 'あ'.repeat(50) + '。' + 'い'.repeat(50) + '。' + 'う'.repeat(50) + '。'
    const chunks = splitForSpeech(text, 120)
    expect(chunks).toHaveLength(2)
    expect(chunks.every((c) => c.length <= 120)).toBe(true)
  })

  it('句点のない長い文は、文字数で強制的に分ける', () => {
    const chunks = splitForSpeech('あ'.repeat(300), 100)
    expect(chunks).toHaveLength(3)
    expect(chunks.every((c) => c.length <= 100)).toBe(true)
  })

  it('内容が欠けない', () => {
    const text = '予想してみよう！どうなるかな？結果を見よう。\nそして考えよう。'
    expect(splitForSpeech(text, 10).join('')).toBe(text.replace(/\s+/g, ''))
  })

  it('空文字は空配列', () => {
    expect(splitForSpeech('  \n ')).toEqual([])
  })
})
