import { describe, expect, it } from 'vitest'
import { DEFAULT_SETTINGS, clampShare, loadSettings, ratioLabel, saveSettings } from './settings'

describe('設定', () => {
  it('既定は 画面 7 : 先生 3', () => {
    expect(DEFAULT_SETTINGS.screenShare).toBe(70)
    expect(ratioLabel(70)).toBe('画面 7 : 先生 3')
  })

  it('範囲に収め、刻み幅にそろえる。数値でないものは既定値', () => {
    expect(clampShare(10)).toBe(50)
    expect(clampShare(99)).toBe(85)
    expect(clampShare(67)).toBe(65)
    expect(clampShare('80')).toBe(80)
    expect(clampShare('abc')).toBe(70)
    expect(clampShare(NaN)).toBe(70)
    expect(clampShare(undefined)).toBe(70)
  })

  it('半端な比は小数で表示する', () => {
    expect(ratioLabel(65)).toBe('画面 6.5 : 先生 3.5')
    expect(ratioLabel(50)).toBe('画面 5 : 先生 5')
  })

  it('保存した値を読み戻せる。壊れた値・保存先なしでも落ちない', () => {
    const store: Record<string, string> = {}
    const storage = { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => void (store[k] = v) }

    saveSettings({ screenShare: 60 }, storage)
    expect(loadSettings(storage).screenShare).toBe(60)

    store['ai-teacher-settings'] = '{broken'
    expect(loadSettings(storage)).toEqual(DEFAULT_SETTINGS)
    store['ai-teacher-settings'] = JSON.stringify({ screenShare: 9999 })
    expect(loadSettings(storage).screenShare).toBe(85) // 不正な値は範囲に収める

    expect(loadSettings(null)).toEqual(DEFAULT_SETTINGS)
    expect(() => saveSettings({ screenShare: 60 }, null)).not.toThrow()
    const throwing = { getItem: () => { throw new Error('blocked') }, setItem: () => { throw new Error('blocked') } }
    expect(loadSettings(throwing)).toEqual(DEFAULT_SETTINGS)
    expect(() => saveSettings({ screenShare: 60 }, throwing)).not.toThrow()
  })
})
