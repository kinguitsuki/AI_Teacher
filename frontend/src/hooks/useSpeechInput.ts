import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getRecognitionCtor, startListening } from '../speechInput'

/**
 * 生徒の声の入力（ブラウザの音声認識）。マイクのボタンを押すと 1 回の発話を聞き、確定したら onFinal に渡す。
 * onBeforeStart: 聞き始める直前に呼ぶ。ここで先生の話を止める。戻り値の関数は、聞き取りが終わったときに 1 回呼ぶ。
 */
export function useSpeechInput(onFinal: (text: string) => void, onBeforeStart?: () => () => void) {
  const Ctor = useMemo(() => getRecognitionCtor(), [])
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState('')
  const [error, setError] = useState<string | null>(null)
  const stopRef = useRef<(() => void) | null>(null)
  const finalRef = useRef(onFinal)
  const beforeStartRef = useRef(onBeforeStart)

  useEffect(() => {
    finalRef.current = onFinal
    beforeStartRef.current = onBeforeStart
  }, [onFinal, onBeforeStart])

  const stop = useCallback(() => stopRef.current?.(), [])

  const toggle = useCallback(() => {
    if (!Ctor) return
    if (stopRef.current) {
      stopRef.current() // 聞き取り中にもう一度押すと、やめる
      return
    }
    setError(null)
    setInterim('')
    setListening(true)
    const release = beforeStartRef.current?.()
    try {
      stopRef.current = startListening(Ctor, {
        onInterim: setInterim,
        onFinal: (text) => finalRef.current(text),
        onError: setError,
        onEnd: () => {
          stopRef.current = null
          setListening(false)
          setInterim('')
          release?.()
        },
      })
    } catch {
      release?.()
      stopRef.current = null
      setListening(false)
      setError('声の入力を始められませんでした。')
    }
  }, [Ctor])

  useEffect(() => () => stopRef.current?.(), []) // 画面を離れるときは、マイクを止める

  const clearError = useCallback(() => setError(null), [])

  return { supported: Ctor !== null, listening, interim, error, toggle, stop, clearError }
}
