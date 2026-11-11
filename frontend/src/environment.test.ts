import { afterEach, describe, expect, it, vi } from 'vitest'
import { DEFAULT_ENV, loadEnv, saveEnv } from './environment'

afterEach(() => {
  vi.unstubAllGlobals()
})

function fakeStorage(initial: Record<string, string> = {}) {
  const data = { ...initial }
  return {
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => void (data[k] = v),
  }
}

describe('environment', () => {
  it('既定はデモ', () => {
    vi.stubGlobal('localStorage', fakeStorage())
    expect(loadEnv()).toBe(DEFAULT_ENV)
    expect(DEFAULT_ENV).toBe('demo')
  })

  it('選んだ環境を覚える', () => {
    vi.stubGlobal('localStorage', fakeStorage())
    saveEnv('local')
    expect(loadEnv()).toBe('local')
  })

  it('壊れた値は、既定に戻す', () => {
    vi.stubGlobal('localStorage', fakeStorage({ 'ai-teacher.env': 'prod' }))
    expect(loadEnv()).toBe('demo')
  })

  it('保存先が使えなくても、例外にしない', () => {
    const broken = {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('blocked')
      },
    }
    vi.stubGlobal('localStorage', broken)
    expect(loadEnv()).toBe('demo')
    expect(() => saveEnv('local')).not.toThrow()
  })
})
