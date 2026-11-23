import type { LiveAvatarSession } from '@heygen/liveavatar-web-sdk'
import { useCallback, useEffect, useRef, useState } from 'react'
import { USE_HEYGEN, api } from '../api'
import { cancelSpeech, prefetchSpeech, speakTeacher, splitForSpeech } from '../speech'
import type { EnvId } from '../types'

// off: 未接続 / connecting: 接続中 / heygen: HeyGen のアバター / browser: ブラウザの音声で代替
export type AvatarMode = 'off' | 'connecting' | 'heygen' | 'browser'

/**
 * HeyGen LiveAvatar（FULL mode・制限モード）の制御。
 *
 * 制限モードでは、アバター内蔵の LLM は勝手に応答しない。生徒の声は文字起こし（USER_TRANSCRIPTION）として
 * 届くので、それをバックエンドの ADK エージェントへ渡し、返ってきた答えを repeat() でアバターに話させる。
 * アバターが使えない間（モック・接続失敗・セッション終了後）は、ブラウザの音声合成で代替する。
 */
export function useAvatar(onUserUtterance: (text: string) => void, env: EnvId = 'demo', runtimeMode: 'demo' | 'production' = 'demo') {
  const videoRef = useRef<HTMLVideoElement>(null)
  const sessionRef = useRef<LiveAvatarSession | null>(null)
  const connectingRef = useRef<Promise<void> | null>(null)
  const endWaiters = useRef(new Set<() => void>())
  const epoch = useRef(0) // interrupt() で進め、古い発話を捨てる
  const queue = useRef<Promise<void>>(Promise.resolve())
  const utteranceHandler = useRef(onUserUtterance)

  const [mode, setMode] = useState<AvatarMode>('off')
  const [speaking, setSpeaking] = useState(false)
  const [muted, setMuted] = useState(false)
  const [sandbox, setSandbox] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    utteranceHandler.current = onUserUtterance
  }, [onUserUtterance])

  const releaseWaiters = useCallback(() => {
    for (const done of [...endWaiters.current]) done()
  }, [])

  const fallToBrowser = useCallback(
    (message: string) => {
      sessionRef.current = null
      setMode('browser')
      setSpeaking(false)
      setNotice(message || null) // 空文字なら、お知らせを出さない
      releaseWaiters()
    },
    [releaseWaiters],
  )

  const connect = useCallback((): Promise<void> => {
    if (runtimeMode === 'demo' || env === 'local' || !USE_HEYGEN) {
      setMode('browser') // デモ・ローカル環境・HeyGen を使わない設定では、外部サービスへ接続しない
      setNotice(null)
      return Promise.resolve()
    }
    if (sessionRef.current) return Promise.resolve()
    if (connectingRef.current) return connectingRef.current

    const run = async () => {
      setMode('connecting')
      setNotice(null)
      try {
        const info = await api.avatarSession()
        if (info.mock || !info.session_token) {
          fallToBrowser('') // HeyGen を使っていない（キー未設定）。エラーではないので、お知らせは出さず、ブラウザの音声で話す
          return
        }

        // SDK（livekit を含む）は大きいため、アバターに接続するときだけ読み込む
        const { AgentEventsEnum, LiveAvatarSession, SessionEvent } = await import('@heygen/liveavatar-web-sdk')
        const session = new LiveAvatarSession(info.session_token, { voiceChat: {}, autoKeepAlive: true })
        session.on(SessionEvent.SESSION_STREAM_READY, () => {
          if (videoRef.current) session.attach(videoRef.current)
        })
        session.on(AgentEventsEnum.AVATAR_SPEAK_STARTED, () => setSpeaking(true))
        session.on(AgentEventsEnum.AVATAR_SPEAK_ENDED, () => {
          setSpeaking(false)
          releaseWaiters()
        })
        session.on(AgentEventsEnum.USER_TRANSCRIPTION, (event) => utteranceHandler.current(event.text))
        session.on(SessionEvent.SESSION_DISCONNECTED, () =>
          fallToBrowser('アバターとの接続が終わりました。ここからはブラウザの音声で続けます。'),
        )

        await session.start()
        sessionRef.current = session
        setSandbox(info.sandbox)
        setMuted(false)
        setMode('heygen')
        if (info.sandbox) setNotice('お試しモードです。約 1 分でアバターとの接続が終わります。')
      } catch {
        fallToBrowser('アバターに接続できませんでした。ブラウザの音声で続けます。')
      }
    }

    connectingRef.current = run().finally(() => {
      connectingRef.current = null
    })
    return connectingRef.current
  }, [env, runtimeMode, fallToBrowser, releaseWaiters])

  // アバターが「話し終えた」イベントを待つ。万一イベントが来なくても止まらないよう、上限時間を設ける
  const speakOnAvatar = useCallback((session: LiveAvatarSession, text: string) => {
    const finished = new Promise<void>((resolve) => {
      const done = () => {
        window.clearTimeout(timer)
        endWaiters.current.delete(done)
        resolve()
      }
      const timer = window.setTimeout(done, 15_000 + text.length * 400)
      endWaiters.current.add(done)
    })
    session.repeat(text)
    return finished
  }, [])

  // onChunk: 1 文ずつ話し始めるたびに呼ばれる（字幕の表示に使う）
  const say = useCallback(
    (text: string, onChunk?: (chunk: string) => void): Promise<void> => {
      const myEpoch = epoch.current
      const speakAll = async () => {
        await connectingRef.current // 接続中なら、ブラウザの音声で先走らず、完了を待つ
        const chunks = splitForSpeech(text)
        for (const [i, chunk] of chunks.entries()) {
          if (epoch.current !== myEpoch) return
          onChunk?.(chunk)
          const session = sessionRef.current
          if (session) {
            await speakOnAvatar(session, chunk)
          } else {
            // 先生の声（API）。次の文を先に取って、文と文のあいだの待ちを減らす。使えなければ、ブラウザの読み上げ
            if (i + 1 < chunks.length) prefetchSpeech(chunks[i + 1])
            await speakTeacher(chunk, () => setSpeaking(true))
            setSpeaking(false)
          }
        }
      }
      const run = queue.current.then(speakAll)
      queue.current = run.catch(() => undefined)
      return run
    },
    [speakOnAvatar],
  )

  const interrupt = useCallback(() => {
    epoch.current += 1
    sessionRef.current?.interrupt()
    cancelSpeech()
    setSpeaking(false)
    releaseWaiters()
  }, [releaseWaiters])

  const disconnect = useCallback(async () => {
    interrupt()
    const session = sessionRef.current
    sessionRef.current = null
    setMode('off')
    setNotice(null)
    try {
      await session?.stop()
    } catch {
      // すでに切断されている場合は無視する
    }
  }, [interrupt])

  const toggleMute = useCallback(async () => {
    const chat = sessionRef.current?.voiceChat
    if (!chat) return
    if (chat.isMuted) await chat.unmute()
    else await chat.mute()
    setMuted(chat.isMuted)
  }, [])

  useEffect(() => () => void disconnect(), [disconnect])

  return { videoRef, mode, speaking, muted, sandbox, notice, connect, disconnect, say, interrupt, toggleMute }
}
