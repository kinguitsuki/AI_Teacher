// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const sdk = vi.hoisted(() => ({ sessions: [] as FakeSession[], start: async () => {} }))
interface FakeSession {
  emit: (event: string, arg?: unknown) => void
  attach: ReturnType<typeof vi.fn>
  stop: ReturnType<typeof vi.fn>
}
vi.mock('@heygen/liveavatar-web-sdk', () => {
  class LiveAvatarSession {
    handlers = new Map<string, (arg?: unknown) => void>()
    voiceChat = { isMuted: false }
    attach = vi.fn()
    interrupt = vi.fn()
    repeat = vi.fn()
    stop = vi.fn(async () => this.emit('disconnected')) // 本物も、自分で切ったときに SESSION_DISCONNECTED を出す
    constructor() {
      sdk.sessions.push(this)
    }
    on(event: string, handler: (arg?: unknown) => void) {
      this.handlers.set(event, handler)
    }
    emit(event: string, arg?: unknown) {
      this.handlers.get(event)?.(arg)
    }
    start() {
      return sdk.start()
    }
  }
  return {
    LiveAvatarSession,
    SessionEvent: { SESSION_STREAM_READY: 'ready', SESSION_DISCONNECTED: 'disconnected' },
    AgentEventsEnum: { AVATAR_SPEAK_STARTED: 'started', AVATAR_SPEAK_ENDED: 'ended', USER_TRANSCRIPTION: 'transcription' },
  }
})
vi.mock('../api', async (original) => ({ ...(await original<typeof import('../api')>()), USE_HEYGEN: true }))

import { ApiError, api } from '../api'
import type { LessonView } from '../types'
import { useAvatar } from './useAvatar'
import { useLessonPolling } from './useLessonPolling'
import { useSpeechInput } from './useSpeechInput'

beforeEach(() => {
  sdk.sessions = []
  sdk.start = async () => {}
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('useAvatar（HeyGen）', () => {
  const setup = (onUtterance = vi.fn()) => {
    vi.spyOn(api, 'avatarSession').mockResolvedValue({ mock: false, session_token: 't', session_id: 's', sandbox: false, max_session_seconds: 60 })
    return { onUtterance, ...renderHook(() => useAvatar(onUtterance, 'demo', 'production')) }
  }

  it('自分で切断したときは「接続が終わりました」を出さない', async () => {
    const { result } = setup()
    await act(() => result.current.connect())
    expect(result.current.mode).toBe('heygen')
    await act(() => result.current.disconnect())
    expect(sdk.sessions[0].stop).toHaveBeenCalled()
    expect(result.current.mode).toBe('off')
    expect(result.current.notice).toBeNull()
  })

  it('サーバー側から切れたときは、お知らせを出してブラウザの音声に替える', async () => {
    const { result } = setup()
    await act(() => result.current.connect())
    act(() => sdk.sessions[0].emit('disconnected'))
    expect(result.current.mode).toBe('browser')
    expect(result.current.notice).toContain('接続が終わりました')
  })

  it('接続の途中で切断したら、遅れて接続できたセッションを切り、アバターを出さない', async () => {
    let started = () => {}
    sdk.start = () => new Promise<void>((r) => (started = r))
    const { result } = setup()
    let connecting: Promise<void> = Promise.resolve()
    await act(async () => {
      connecting = result.current.connect()
      await vi.waitFor(() => expect(sdk.sessions).toHaveLength(1))
    })
    await act(() => result.current.disconnect())
    await connecting // 接続の完了を待たずに終わる
    await act(async () => started())
    await vi.waitFor(() => expect(sdk.sessions[0].stop).toHaveBeenCalled())
    expect(result.current.mode).toBe('off')
  })

  it('つなぎ直したあと、古い接続のイベントは無視する', async () => {
    const { result, onUtterance } = setup()
    await act(() => result.current.connect())
    await act(() => result.current.disconnect())
    await act(() => result.current.connect())
    act(() => {
      sdk.sessions[0].emit('transcription', { text: '古い声' })
      sdk.sessions[0].emit('disconnected')
    })
    expect(onUtterance).not.toHaveBeenCalled()
    expect(result.current.mode).toBe('heygen')
  })

  it('映像が届いたあとに <video> が付いたら、そこに映す', async () => {
    const { result } = setup()
    await act(() => result.current.connect())
    act(() => sdk.sessions[0].emit('ready'))
    expect(sdk.sessions[0].attach).not.toHaveBeenCalled()
    const video = document.createElement('video')
    act(() => result.current.videoRef(video))
    expect(sdk.sessions[0].attach).toHaveBeenCalledWith(video)
  })
})

describe('useLessonPolling', () => {
  const setup = () => {
    vi.useFakeTimers()
    const onError = vi.fn()
    const onSnapshot = vi.fn()
    return { onError, onSnapshot, ...renderHook(() => useLessonPolling(onSnapshot, onError)) }
  }

  it('404 は再試行せず、すぐに知らせる', async () => {
    const get = vi.spyOn(api, 'getLesson').mockRejectedValue(new ApiError(404, 'なし'))
    const { result, onError } = setup()
    result.current.start('x')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(get).toHaveBeenCalledOnce()
    expect(onError).toHaveBeenCalledOnce()
  })

  it('混雑（429）やサーバーの失敗は再試行し、5 回続いたら一度だけ知らせて終わる', async () => {
    const get = vi.spyOn(api, 'getLesson').mockRejectedValueOnce(new ApiError(429, '混雑')).mockRejectedValue(new ApiError(502, '失敗'))
    const { result, onError } = setup()
    result.current.start('x')
    await vi.advanceTimersByTimeAsync(60_000)
    expect(get).toHaveBeenCalledTimes(5)
    expect(onError).toHaveBeenCalledOnce()
  })

  it('止めると通信を中断し、遅れて届いた結果も渡さない', async () => {
    let resolve: (v: LessonView) => void = () => {}
    const get = vi.spyOn(api, 'getLesson').mockReturnValue(new Promise((r) => (resolve = r)))
    const { result, onSnapshot, onError } = setup()
    result.current.start('x')
    await vi.advanceTimersByTimeAsync(0)
    result.current.stop()
    expect(get.mock.calls[0][1]?.aborted).toBe(true)
    resolve({ status: 'ready' } as LessonView)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(onSnapshot).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
    expect(get).toHaveBeenCalledOnce()
  })
})

describe('useSpeechInput', () => {
  it('聞き始める前に先生の話を止め、聞き取りが終わったら知らせる', () => {
    const order: string[] = []
    let recognition: { onend: (() => void) | null } | undefined
    vi.stubGlobal('SpeechRecognition', class {
      onend: (() => void) | null = null
      constructor() { recognition = this }
      start() { order.push('start') }
      stop() {}
      abort() { this.onend?.() }
    })
    const { result } = renderHook(() =>
      useSpeechInput(vi.fn(), () => {
        order.push('pause')
        return () => order.push('release')
      }),
    )
    act(() => result.current.toggle())
    expect(order).toEqual(['pause', 'start'])
    act(() => recognition?.onend?.())
    expect(order).toEqual(['pause', 'start', 'release'])
  })
})
