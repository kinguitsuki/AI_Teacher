import { describe, expect, it } from 'vitest'
import { MAX_SCENARIO_BYTES, MINUTES, formatSize, slideCountFor, validateScenarioFile } from './scenarioFile'

describe('授業シナリオのファイル', () => {
  it('PDF、Markdown、Excel（.xlsx）を受け付ける（大文字の拡張子も）', () => {
    expect(validateScenarioFile({ name: '授業.pdf', size: 1000 })).toBeNull()
    expect(validateScenarioFile({ name: 'A.PDF', size: 1000 })).toBeNull()
    expect(validateScenarioFile({ name: 'a.md', size: 1000 })).toBeNull()
    expect(validateScenarioFile({ name: '年間計画.XLSX', size: 1000 })).toBeNull()
  })

  it('画像・.txt・Word 文書などは、対応する形式を選ぶよう案内する', () => {
    for (const name of ['指導案.png', 'scan.JPG', 'a.webp', 'a.txt', 'a.docx', 'a']) {
      expect(validateScenarioFile({ name, size: 1000 })).toContain('PDF')
    }
  })

  it('ほかの種類・空・大きすぎるファイルは、理由を返す', () => {
    expect(validateScenarioFile({ name: 'a.exe', size: 1000 })).toContain('PDF')
    expect(validateScenarioFile({ name: 'a.pdf', size: 0 })).toContain('空')
    expect(validateScenarioFile({ name: 'a.pdf', size: MAX_SCENARIO_BYTES })).toBeNull()
    expect(validateScenarioFile({ name: 'a.pdf', size: MAX_SCENARIO_BYTES + 1 })).toContain('5MB')
  })

  it('大きさを読みやすく表示する', () => {
    expect(formatSize(500)).toBe('500B')
    expect(formatSize(2048)).toBe('2KB')
    expect(formatSize(3 * 1024 * 1024)).toBe('3.0MB')
  })
})

describe('授業の長さ', () => {
  it('5 分刻みで 60 分まで。初期値も範囲の中の 5 分刻み', () => {
    expect([MINUTES.min, MINUTES.max, MINUTES.step]).toEqual([5, 60, 5])
    expect(MINUTES.initial % MINUTES.step).toBe(0)
    expect(MINUTES.initial).toBeGreaterThanOrEqual(MINUTES.min)
    expect(MINUTES.initial).toBeLessThanOrEqual(MINUTES.max)
  })

  it('見込みのスライド枚数は、5 分に 1 枚で 3〜12 枚（サーバーの slide_limit と同じ）', () => {
    expect([5, 15, 30, 45, 60].map(slideCountFor)).toEqual([3, 3, 6, 9, 12])
  })
})
