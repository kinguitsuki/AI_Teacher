import { ApiError, api, getRuntimeMode } from './api'

// 長い台本を、アバターに話させやすい長さに分ける。
// 1 文ずつ送り、1 つ話し終わるのを待ってから次を送る（キューの仕様に依存しないため）。

const SENTENCE_END = /(?<=[。！？!?\n])/

export function splitForSpeech(text: string, maxLength = 120): string[] {
  const sentences = text
    .split(SENTENCE_END)
    .map((s) => s.trim())
    .filter(Boolean)

  const chunks: string[] = []
  let current = ''
  for (const sentence of sentences) {
    // 1 文が長すぎる場合は、文字数で強制的に分ける
    for (const piece of hardSplit(sentence, maxLength)) {
      if (current && current.length + piece.length > maxLength) {
        chunks.push(current)
        current = ''
      }
      current += piece
    }
  }
  if (current) chunks.push(current)
  return chunks
}

function hardSplit(sentence: string, maxLength: number): string[] {
  if (sentence.length <= maxLength) return [sentence]
  const pieces: string[] = []
  for (let i = 0; i < sentence.length; i += maxLength) pieces.push(sentence.slice(i, i + maxLength))
  return pieces
}

// アバターが使えないとき（モック・接続失敗・セッション終了後）の代替。ブラウザ標準の音声合成で読み上げる。
export function speakWithBrowser(text: string, onStart?: () => void): Promise<void> {
  return new Promise((resolve) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return resolve()

    // 日本語の音声が入っていない環境では onend が来ないことがある。授業の進行が止まらないよう上限時間を設ける
    const timer = window.setTimeout(resolve, 2000 + text.length * 250)
    const finish = () => {
      window.clearTimeout(timer)
      resolve()
    }

    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'ja-JP'
    utterance.onstart = () => onStart?.()
    utterance.onend = finish
    utterance.onerror = finish
    window.speechSynthesis.speak(utterance)
  })
}

export function cancelBrowserSpeech(): void {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel()
}

// --- 先生の声（Gemini の音声合成 API）。使えないときは、ブラウザの読み上げに戻る ---------------------------------

// 次の文を先に取っておく（文と文のあいだの待ちを減らす）。再生に使ったら、取り除く
const prefetched = new Map<string, { blob: Promise<Blob>; abort: AbortController }>()
let active: { abort: AbortController; audio: HTMLAudioElement | null; finish: () => void } | null = null
let unavailableIn: string | null = null // 404（モック・無効）が返った動作モード。そのモードでは、以降は API を呼ばない
const apiUnavailable = () => unavailableIn === getRuntimeMode()

export function prefetchSpeech(text: string): void {
  if (apiUnavailable() || prefetched.has(text)) return
  const abort = new AbortController()
  const entry = { blob: api.speech(text, abort.signal), abort }
  entry.blob.catch(() => {
    if (prefetched.get(text) === entry) prefetched.delete(text) // 失敗は、再生のときに、ブラウザの読み上げへ回す
  })
  prefetched.set(text, entry)
}

function playBlob(blob: Blob, onStart?: () => void): Promise<void> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    const finish = () => {
      URL.revokeObjectURL(url)
      audio.onended = audio.onerror = null
      if (active && active.audio === audio) active = null
      resolve()
    }
    if (active) active.audio = audio
    if (active) active.finish = finish
    audio.onplaying = () => onStart?.()
    audio.onended = finish
    audio.onerror = finish
    audio.play().catch(finish) // 自動再生が止められても、授業の進行は止めない
  })
}

/** 先生の声で話す。API の声を優先し、使えない・失敗したときは、ブラウザの読み上げで話す。 */
export async function speakTeacher(text: string, onStart?: () => void): Promise<void> {
  const abort = new AbortController()
  const me = { abort, audio: null as HTMLAudioElement | null, finish: () => {} }
  active = me
  try {
    if (apiUnavailable()) throw new Error('unavailable')
    const ahead = prefetched.get(text)
    prefetched.delete(text)
    if (ahead) abort.signal.addEventListener('abort', () => ahead.abort.abort()) // 先に取っている途中で止めたときも、通信を中断する
    const blob = await (ahead?.blob ?? api.speech(text, abort.signal))
    if (abort.signal.aborted) return
    await playBlob(blob, onStart)
  } catch (e) {
    if (abort.signal.aborted) return
    if (e instanceof ApiError && e.status === 404) unavailableIn = getRuntimeMode()
    if (active === me) active = null
    await speakWithBrowser(text, onStart)
  }
}

/** 話を止める（API の声・ブラウザの読み上げの、どちらも）。 */
export function cancelSpeech(): void {
  if (active) {
    active.abort.abort()
    active.audio?.pause()
    active.finish()
    active = null
  }
  for (const entry of prefetched.values()) entry.abort.abort()
  prefetched.clear()
  cancelBrowserSpeech()
}
