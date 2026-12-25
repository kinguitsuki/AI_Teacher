// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AdminError, adminApi, type AdminUnit } from '../adminApi'
import { api } from '../api'
import type { useAvatar } from '../hooks/useAvatar'
import type { Phase } from '../lessonFlow'
import type { McpItem } from '../types'
import { AdminPanel } from './AdminPanel'
import { ErrorBoundary } from './ErrorBoundary'
import { LessonStage } from './LessonStage'
import { McpForm } from './McpForm'

const flush = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve() })
const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole('button', { name, hidden: true }))
  await flush()
}

beforeEach(() => {
  HTMLMediaElement.prototype.play = vi.fn(async () => {})
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.load = vi.fn()
})
afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.restoreAllMocks()
})

describe('LessonStage', () => {
  const avatar = { videoRef: () => {}, mode: 'browser', speaking: false, muted: false, notice: null } as unknown as ReturnType<typeof useAvatar>
  const stage = (phase: Phase, onVideoEnded: () => void) => (
    <LessonStage
      avatar={avatar} runtimeMode="demo" phase={phase} videoSrc="/v.mp4" videoSample={false} videoPreparing={false} statusMessage={null}
      caption={null} canQuiz={false} heading={{ label: '', title: '' }} media="video" slides={[]} slideIndex={-1} onSlideIndex={() => {}}
      onVideoEnded={onVideoEnded} replaying={false} onReplay={() => {}} onReplayEnd={() => {}} onOpenQuiz={() => {}} onStop={() => {}} onExit={() => {}}
      screenShare={70} onOpenSettings={() => {}} env="demo" clipSrc={null} onClipEnded={() => {}} favorite={null}
    />
  )

  it('導入中に映像の読み込みが失敗していたら、見せるときに読み込み直し、また失敗したら先へ進む', () => {
    const onVideoEnded = vi.fn()
    const { rerender } = render(stage('intro', onVideoEnded))
    const video = screen.getByLabelText('授業の映像')
    fireEvent.error(video)
    expect(onVideoEnded).not.toHaveBeenCalled()

    rerender(stage('watching', onVideoEnded))
    expect(HTMLMediaElement.prototype.load).toHaveBeenCalledOnce()
    fireEvent.error(video)
    expect(onVideoEnded).toHaveBeenCalledOnce()
  })
})

describe('AdminPanel', () => {
  const unit: AdminUnit = { id: 'u', subject: '理科', grade: '中学生', title: '光合成', media: 'slides', lesson: true, video: null, teacher_video: false, speech_done: 0, speech_total: 1, busy: false, message: null }

  it('操作のエラーは、そのあとの更新が成功しても消えない', async () => {
    sessionStorage.setItem('ai-teacher-admin-token', 't')
    vi.spyOn(adminApi, 'units').mockResolvedValue([unit])
    vi.spyOn(adminApi, 'remove').mockRejectedValue(new AdminError(409, 'この単元は、すでに作成中です'))
    vi.stubGlobal('confirm', () => true)
    render(<AdminPanel onClose={() => {}} />)
    await flush()
    await click('台本を削除')
    expect(adminApi.units).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('alert').textContent).toContain('すでに作成中です')
  })

  it('更新に失敗しても、前に取得した一覧を残す', async () => {
    sessionStorage.setItem('ai-teacher-admin-token', 't')
    vi.spyOn(adminApi, 'units').mockResolvedValueOnce([unit]).mockRejectedValue(new AdminError(500, '一時的な失敗'))
    render(<AdminPanel onClose={() => {}} />)
    await flush()
    await click('更新')
    expect(screen.getByRole('alert').textContent).toContain('一時的な失敗')
    expect(screen.getByText('光合成')).toBeTruthy()
  })
})

describe('McpForm', () => {
  it('検索中に別の連携先を選んだら、遅れて届いた前の結果を出さず、すぐに次の検索ができる', async () => {
    let resolve: (v: { items: McpItem[] }) => void = () => {}
    vi.spyOn(api, 'getMcpConnectors').mockResolvedValue([
      { id: 'a', name: 'サービスA', description: '' },
      { id: 'b', name: 'サービスB', description: '' },
    ])
    const search = vi.spyOn(api, 'searchMcp').mockReturnValueOnce(new Promise((r) => (resolve = r)))
    render(<McpForm busy={false} onBack={() => {}} onSubmit={() => {}} />)
    await flush()
    await click(/サービスA/)
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '光合成' } })
    await click('検索')
    await click(/サービスB/)
    expect(search.mock.calls[0][2]?.aborted).toBe(true)
    expect(screen.getByRole<HTMLButtonElement>('button', { name: '検索' }).disabled).toBe(false)
    resolve({ items: [{ id: '1', title: 'Aの教材', summary: '' }] })
    await flush()
    expect(screen.queryByText('Aの教材')).toBeNull()
  })
})

describe('ErrorBoundary', () => {
  it('描画中のエラーで、案内の画面を出す（エラーの中身は出さない）', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const Broken = () => {
      throw new Error('internal detail')
    }
    render(<ErrorBoundary><Broken /></ErrorBoundary>)
    expect(screen.getByRole('alert').textContent).toContain('画面を表示できませんでした')
    expect(document.body.textContent).not.toContain('internal detail')
  })
})
