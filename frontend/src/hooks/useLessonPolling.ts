import { useCallback, useEffect, useRef } from 'react'
import { api } from '../api'
import type { LessonView } from '../types'

const INTERVAL_MS = 2000
const MAX_CONSECUTIVE_FAILURES = 5

const isTerminal = (view: LessonView) => view.status === 'ready' || view.status === 'refused' || view.status === 'failed'

/** 授業の準備（設計と動画生成）が終わるまで、定期的に状況を取りに行く。 */
export function useLessonPolling(onSnapshot: (view: LessonView) => void, onError: (error: unknown) => void) {
  const handlers = useRef({ onSnapshot, onError })
  const stopRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    handlers.current = { onSnapshot, onError }
  }, [onSnapshot, onError])

  const stop = useCallback(() => stopRef.current(), [])

  const start = useCallback((lessonId: string) => {
    stopRef.current()
    let cancelled = false
    let failures = 0
    let timer = 0

    const tick = async () => {
      if (cancelled) return
      try {
        const view = await api.getLesson(lessonId)
        failures = 0
        if (cancelled) return
        handlers.current.onSnapshot(view)
        if (isTerminal(view)) return
      } catch (error) {
        failures += 1
        if (failures >= MAX_CONSECUTIVE_FAILURES) {
          handlers.current.onError(error)
          return
        }
      }
      timer = window.setTimeout(tick, INTERVAL_MS)
    }

    timer = window.setTimeout(tick, 0)
    stopRef.current = () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => stop, [stop])

  return { start, stop }
}
