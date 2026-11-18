import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getRecognitionCtor, startListening } from '../speechInput'

/**
 * 生徒の声の入力（ブラウザの音声認識）。マイクのボタンを押すと 1 回の発話を聞き、確定したら onFinal に渡す。
 * 先生が話している間の開始可否は、呼び出し側が入力ボタンで制御する。
 */
export function useSpeechInput(onFinal: (text: string) => void) {
  const Ctor = useMemo(() => getRecognitionCtor(), [])
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState('')
  const [error, setError] = useState<string | null>(null)
  const stopRef = useRef<(() => void) | null>(null)
  const finalRef = useRef(onFinal)

  useEffect(() => {
    finalRef.current = onFinal
  }, [onFinal])

  const toggle = useCallback(() => {
    if (!Ctor) return
    if (stopRef.current) {
      stopRef.current() // 聞き取り中にもう一度押すと、やめる
      return
    }
    setError(null)
    setInterim('')
    setListening(true)
    try {
      stopRef.current = startListening(Ctor, {
        onInterim: setInterim,
        onFinal: (text) => finalRef.current(text),
        onError: setError,
        onEnd: () => {
          stopRef.current = null
          setListening(false)
          setInterim('')
        },
      })
    } catch {
      stopRef.current = null
      setListening(false)
      setError('声の入力を始められませんでした。')
    }
  }, [Ctor])

  useEffect(() => () => stopRef.current?.(), []) // 画面を離れるときは、マイクを止める

  const clearError = useCallback(() => setError(null), [])

  return { supported: Ctor !== null, listening, interim, error, toggle, clearError }
}
