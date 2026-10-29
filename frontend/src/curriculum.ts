import type { CurriculumSubject, CurriculumUnit, Grade } from './types'

export const GRADES: Grade[] = ['小学生', '中学生', '高校生']
export type GradeFilter = Grade | 'すべて'

/** 学年で絞り込む（'すべて' はそのまま）。 */
export function filterUnits(units: CurriculumUnit[], grade: GradeFilter): CurriculumUnit[] {
  return grade === 'すべて' ? units : units.filter((u) => u.grade === grade)
}

/** 学年ごとの単元数。絞り込みボタンに「(3)」のように出して、空の学年を選ばせないために使う。 */
export function countByGrade(units: CurriculumUnit[]): Record<GradeFilter, number> {
  const counts: Record<GradeFilter, number> = { すべて: units.length, 小学生: 0, 中学生: 0, 高校生: 0 }
  for (const u of units) counts[u.grade] += 1
  return counts
}

/** 教科名から、その教科の単元を取り出す。見つからなければ空配列。 */
export function unitsOf(subjects: CurriculumSubject[], subject: string): CurriculumUnit[] {
  return subjects.find((s) => s.subject === subject)?.units ?? []
}
