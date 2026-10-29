import { describe, expect, it } from 'vitest'
import { countByGrade, filterUnits, unitsOf } from './curriculum'
import type { CurriculumSubject, CurriculumUnit } from './types'

const unit = (id: string, grade: CurriculumUnit['grade']): CurriculumUnit => ({ id, grade, title: id, summary: '', media: 'video' })
const units = [unit('a', '小学生'), unit('b', '中学生'), unit('c', '中学生'), unit('d', '高校生')]

describe('カリキュラムの選択', () => {
  it('学年で絞り込む。「すべて」は絞り込まない', () => {
    expect(filterUnits(units, 'すべて')).toHaveLength(4)
    expect(filterUnits(units, '中学生').map((u) => u.id)).toEqual(['b', 'c'])
  })

  it('学年ごとの単元数を数える', () => {
    expect(countByGrade(units)).toEqual({ すべて: 4, 小学生: 1, 中学生: 2, 高校生: 1 })
  })

  it('教科の単元を取り出す。無い教科は空', () => {
    const subjects: CurriculumSubject[] = [{ subject: '理科', units }]
    expect(unitsOf(subjects, '理科')).toHaveLength(4)
    expect(unitsOf(subjects, '体育')).toEqual([])
  })
})
