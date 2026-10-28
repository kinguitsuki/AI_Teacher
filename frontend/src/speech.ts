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
