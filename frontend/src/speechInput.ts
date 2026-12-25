// 生徒の声の入力（ブラウザの音声認識。Web Speech API）。HeyGen のアバターに接続していないときに使う。
//
// ボタンを押している間（1 回の発話）だけ聞く方式にしている。常時聞いていると、先生の声（ブラウザの音声合成）を
// 拾って、自分の声と取り違えてしまうため。先生が話しているときは、話を止めてから聞き始める（useSpeechInput の onBeforeStart）。
// 注意: Edge / Chrome の音声認識は、音声がブラウザの提供元のサーバーへ送られて文字になる。

export interface RecognitionResultLike {
  readonly isFinal: boolean
  readonly length: number
  readonly [index: number]: { readonly transcript: string }
}
export interface RecognitionEventLike {
  readonly results: ArrayLike<RecognitionResultLike>
}
export interface RecognitionLike {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
  onresult: ((event: RecognitionEventLike) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
export type RecognitionCtor = new () => RecognitionLike

/** このブラウザの音声認識。無ければ null（その場合、マイクのボタンは出さない）。 */
export function getRecognitionCtor(scope: unknown = globalThis): RecognitionCtor | null {
  const s = scope as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return s.SpeechRecognition ?? s.webkitSpeechRecognition ?? null
}

/** 認識結果を、確定した文字と、途中の文字に分ける。 */
export function transcriptOf(event: RecognitionEventLike): { final: string; interim: string } {
  let final = ''
  let interim = ''
  for (let i = 0; i < event.results.length; i++) {
    const result = event.results[i]
    const text = result[0]?.transcript ?? ''
    if (result.isFinal) final += text
    else interim += text
  }
  return { final: final.trim(), interim: interim.trim() }
}

/** エラーコードを、生徒に見せる文言にする。null は「黙って終える」（話さなかっただけ）。 */
export function errorMessage(code: string): string | null {
  switch (code) {
    case 'no-speech':
    case 'aborted':
      return null
    case 'not-allowed':
    case 'service-not-allowed':
      return 'マイクが許可されていません。ブラウザのアドレス欄から、このサイトのマイクを許可してください。'
    case 'audio-capture':
      return 'マイクが見つかりません。接続を確認してください。'
    case 'network':
      return '音声認識につながりませんでした。ネットワークを確認してください。'
    default:
      return '声をうまく聞き取れませんでした。もう一度試してください。'
  }
}

export interface ListenHandlers {
  onInterim: (text: string) => void
  onFinal: (text: string) => void // 確定した発話。1 回の聞き取りにつき、多くて 1 回
  onError: (message: string) => void
  onEnd: () => void
}

/** 1 回分の発話を聞く。戻り値の関数で、途中でやめられる。 */
export function startListening(Ctor: RecognitionCtor, handlers: ListenHandlers, lang = 'ja-JP'): () => void {
  const recognition = new Ctor()
  recognition.lang = lang
  recognition.interimResults = true
  recognition.continuous = false
  recognition.maxAlternatives = 1

  let delivered = false
  recognition.onresult = (event) => {
    const { final, interim } = transcriptOf(event)
    if (final && !delivered) {
      delivered = true
      handlers.onFinal(final.slice(0, 300)) // 質問の最大長に合わせる
      recognition.stop()
    } else if (interim && !delivered) {
      handlers.onInterim(interim)
    }
  }
  recognition.onerror = (event) => {
    const message = errorMessage(event.error)
    if (message) handlers.onError(message)
  }
  recognition.onend = () => handlers.onEnd()

  recognition.start()
  return () => recognition.abort()
}
