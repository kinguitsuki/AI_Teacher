import { useCallback, useEffect, useRef } from 'react'
import { ApiError, api } from '../api'
import type { LessonView } from '../types'

const INTERVAL_MS = 2000
const MAX_CONSECUTIVE_FAILURES = 5

const isTerminal = (view: LessonView) => view.status === 'ready' || view.status === 'refused' || view.status === 'failed'

// 授業が無い・権限がないなどの 4xx は、待っても変わらない。408 と 429（混雑）だけは、時間をおけば通ることがある
const isPermanent = (error: unknown) =>
  error instanceof ApiError && error.status >= 400 && error.status < 500 && error.status !== 408 && error.status !== 429

/** 授業の準備（設計と動画生成）が終わるまで、定期的に状況を取りに行く。onError は、あきらめたときに 1 回だけ呼ぶ。 */
export function useLessonPolling(onSnapshot: (view: LessonView) => void, onError: (error: unknown) => void) {
  const handlers = useRef({ onSnapshot, onError })
  const stopRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    handlers.current = { onSnapshot, onError }
  }, [onSnapshot, onError])

  const stop = useCallback(() => stopRef.current(), [])

  const start = useCallback((lessonId: string) => {
    stopRef.current()
    const abort = new AbortController()
    let failures = 0
    let timer = 0

    const tick = async () => {
      try {
        const view = await api.getLesson(lessonId, abort.signal)
        failures = 0
        if (abort.signal.aborted) return
        handlers.current.onSnapshot(view)
        if (isTerminal(view)) return
      } catch (error) {
        if (abort.signal.aborted) return
        failures += 1
        if (isPermanent(error) || failures >= MAX_CONSECUTIVE_FAILURES) {
          handlers.current.onError(error)
          return
        }
      }
      if (!abort.signal.aborted) timer = window.setTimeout(tick, INTERVAL_MS)
    }

    timer = window.setTimeout(tick, 0)
    stopRef.current = () => {
      abort.abort()
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => stop, [stop])

  return { start, stop }
}
