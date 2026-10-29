import { describe, expect, it } from 'vitest'
import { MAX_SCENARIO_BYTES, formatSize, validateScenarioFile } from './scenarioFile'

describe('授業シナリオのファイル', () => {
  it('PDF・テキスト・Markdown は受け付ける（大文字の拡張子も）', () => {
    expect(validateScenarioFile({ name: '授業.pdf', size: 1000 })).toBeNull()
    expect(validateScenarioFile({ name: 'a.TXT', size: 1000 })).toBeNull()
    expect(validateScenarioFile({ name: 'a.md', size: 1000 })).toBeNull()
  })

  it('写真・スキャンした指導案（画像）も受け付ける', () => {
    for (const name of ['指導案.png', 'scan.JPG', 'scan.jpeg', 'scan.webp']) {
      expect(validateScenarioFile({ name, size: 1000 })).toBeNull()
    }
    expect(validateScenarioFile({ name: 'a.gif', size: 1000 })).toContain('画像')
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
