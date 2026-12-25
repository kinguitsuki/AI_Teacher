import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../api'
import type { ChatMessage } from '../components/DialoguePanel'
import { initialFlowState, step, type FlowEvent, type FlowState } from '../lessonFlow'
import { LessonSession } from '../lessonSession'
import type { AnswerMode, EnvId, Slide } from '../types'
import { useAvatar } from './useAvatar'

export const errorText = (error: unknown) =>
  error instanceof ApiError ? error.message : '通信に失敗しました。もう一度お試しください。'

const ignore = () => undefined

/**
 * 授業の進行。状態機械（lessonFlow）の指示どおりに先生に話させ、質問・聞き取り・映像の見直しの間は、進行を待たせる。
 *
 * 授業ごとに LessonSession を 1 つ作る。待つ処理は、始めたときのセッションを持ち、待ったあとに ended を確かめる。
 * 退出したあとに届いた返答や、話し終わりが、次の授業や選択画面に出ないようにするため。
 */
export function useLessonFlow(env: EnvId, runtime: 'demo' | 'production') {
  const [flow, setFlow] = useState<FlowState>(initialFlowState)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [caption, setCaption] = useState<string | null>(null)
  const [chatBusy, setChatBusy] = useState(false)
  const [lastReply, setLastReply] = useState<string | null>(null) // 先生の最新の返答（質問欄の上に出す）
  const [slideIndex, setSlideIndex] = useState(-1) // 資料の授業で、いま出しているスライド（-1 は、はじめの画面）
  const [clipSrc, setClipSrc] = useState<string | null>(null) // いま再生する先生の動画
  const [replaying, setReplaying] = useState(false) // 授業のあとで、映像をもう一度見ている
  // 先生の答え方: 既定は「まず自分で考える」（答えをもらうだけにならないように）。「答えを教えて」でいつでも教えてもらえる
  const [answerMode, setAnswerMode] = useState<AnswerMode>('think')

  const flowRef = useRef<FlowState>(initialFlowState)
  const sessionRef = useRef<LessonSession | null>(null)
  const chatBusyRef = useRef(false)
  const replayHold = useRef<(() => void) | null>(null)
  const answerModeRef = useRef(answerMode)
  const envRef = useRef(env)
  const talkAvailable = useRef(false) // 先生の映像（単元用）を、LessonStage が出せるか
  useEffect(() => {
    answerModeRef.current = answerMode
    envRef.current = env
    talkAvailable.current = runtime === 'production' && env !== 'local'
  }, [answerMode, env, runtime])

  // useAvatar は「生徒の声」を受け取る関数を要求し、その関数は avatar を使う。循環を ref で解く
  const avatarRef = useRef<ReturnType<typeof useAvatar> | null>(null)
  // 事前に作った先生の動画の再生が終わる（または止められる）と呼ぶ
  const clipDone = useRef<(() => void) | null>(null)
  const endClip = useCallback(() => clipDone.current?.(), [])

  const playClip = useCallback((src: string, text: string): Promise<void> => {
    endClip() // 前の動画が残っていれば、そこで終える（待っている側を止めたままにしない）
    return new Promise<void>((resolve) => {
      const done = () => {
        clipDone.current = null
        setClipSrc(null)
        setCaption(null)
        resolve()
      }
      clipDone.current = done
      setClipSrc(src)
      setCaption(text) // 動画のあいだ、字幕は台詞をそのまま出す
    })
  }, [endClip])

  // 先生が話す。会話の履歴に残し、話している間は字幕（1 文ずつ）を出す
  const speak = useCallback(
    (text: string): Promise<void> => {
      setMessages((m) => [...m, { role: 'teacher', text }])
      const clip = envRef.current === 'local' ? (flowRef.current.view?.clips ?? []).find((c) => c.text === text) : undefined
      const src = clip ? api.clipSrc(clip.url) : null
      if (src) return playClip(src, text) // 口の同期つきの動画で話す
      const said = avatarRef.current?.say(text, setCaption) ?? Promise.resolve()
      return said.catch(ignore).finally(() => setCaption(null)) // 声の失敗で、授業の進行を止めない
    },
    [playClip],
  )

  // 資料（スライド）の授業: 先生が 1 枚ずつ説明し、説明に合わせて画面のスライドが切り替わる。
  // 生徒が話しかけたり「話を止める」を押したりしたら、そこで説明をやめる（token で見分ける）。
  const narrationToken = useRef(0)
  const stopTalking = useCallback(() => {
    narrationToken.current += 1
    endClip()
    avatarRef.current?.interrupt()
  }, [endClip])
  const narrateSlides = useCallback(
    async (slides: Slide[]) => {
      const token = ++narrationToken.current
      for (let i = 0; i < slides.length; i++) {
        if (narrationToken.current !== token) break
        setSlideIndex(i)
        await speak(slides[i].narration)
      }
    },
    [speak],
  )

  // 授業のはじめのあいさつ。声は授業と同じ音声合成で「こんにちは」と話す。
  // 映像の単元（本物のモード）では、先生の映像（LessonStage）が、声が話している間だけ動く。動画をもう 1 つ重ねない。
  // それ以外は、事前に作った先生の動画を、声が話している間だけ流す（声が終わったら、動画も止める）
  const greet = useCallback((lessonId?: string): Promise<void> => {
    setCaption('こんにちは！')
    const useClip = !talkAvailable.current
    if (useClip) setClipSrc(api.teacherVideoSrc(lessonId))
    const voice = (avatarRef.current?.say('こんにちは。') ?? Promise.resolve()).catch(ignore)
    return voice.finally(() => {
      if (useClip) setClipSrc(null)
      setCaption(null)
    })
  }, [])

  // 授業の進行: 状態機械に出来事を渡し、「話すべき文言」が返ったら先生に話させる。
  // 話し終えたら speechEnded を送り、次の段階（映像への切り替え・解説・質問タイム）へ進める。
  const send = useCallback(
    (event: FlowEvent) => {
      const result = step(flowRef.current, event)
      flowRef.current = result.state
      setFlow(result.state)
      const { say, speech } = result
      const session = sessionRef.current
      if (!say || !speech || !session) return
      const slides = result.state.view?.lesson?.slides ?? []
      const useSlides = result.explain && result.state.view?.media === 'slides' && slides.length > 0

      const run = async () => {
        if (!session.greeted) {
          session.greeted = true
          await greet(session.id ?? undefined)
          await session.advanceReady()
          if (session.ended) return // あいさつの途中で退出した
        }
        await (useSlides ? narrateSlides(slides) : speak(say))
        // 割り込んだ質問の返答などが終わってから、次の段階へ進む（返答に次の台詞が重ならない）
        await session.advanceReady()
        if (!session.ended) send({ type: 'speechEnded', speech })
      }
      void run()
    },
    [speak, narrateSlides, greet],
  )

  const askTeacher = useCallback(
    async (raw: string, mode?: AnswerMode) => {
      const message = raw.trim().slice(0, 500)
      const session = sessionRef.current
      // 映像の再生中・クイズ中は、先生は声を出さない
      const quiet = () => replayHold.current !== null || ['watching', 'quiz'].includes(flowRef.current.phase)
      if (!session?.id || !message || chatBusyRef.current || quiet() || !flowRef.current.view?.lesson) return

      // 先生が話している途中でも質問できる。話を止めて、質問に答える。返答を話し終えるまで、授業は進めない
      // （止める前に hold を取る。前の質問の返答を止めたとたんに、授業が再開しないように）
      const release = session.hold()
      stopTalking()

      chatBusyRef.current = true
      setChatBusy(true)
      setLastReply(null)
      setMessages((m) => [...m, { role: 'student', text: message }])
      try {
        const { reply } = await api.chat(session.id, message, mode ?? answerModeRef.current, session.signal)
        if (session.ended) return // 退出したあとの返答は、次の授業に出さない
        setLastReply(reply)
        if (quiet()) {
          setMessages((m) => [...m, { role: 'teacher', text: reply }]) // 待つ間に映像・クイズが始まっていたら、文字だけ
          release()
        } else {
          void speak(reply).finally(release)
        }
      } catch (e) {
        release()
        if (session.ended) return
        setMessages((m) => [...m, { role: 'teacher', text: errorText(e) }])
        setLastReply(errorText(e))
      } finally {
        if (!session.ended) {
          chatBusyRef.current = false
          setChatBusy(false)
        }
      }
    },
    [speak, stopTalking],
  )

  const avatar = useAvatar(askTeacher, env, runtime)
  avatarRef.current = avatar

  /** 生徒の声を聞き始める前に呼ぶ。先生の話を止め、聞き取りが終わる（戻り値を呼ぶ）まで、次の台詞を話さない */
  const pauseToListen = useCallback((): (() => void) => {
    const release = sessionRef.current?.hold() ?? ignore
    stopTalking()
    return release
  }, [stopTalking])

  // 映像をもう一度見る。声と重ならないよう、話を止め、見終わるまで次の台詞を話さない
  const startReplay = useCallback(() => {
    if (!sessionRef.current || replayHold.current) return
    replayHold.current = sessionRef.current.hold()
    stopTalking()
    setReplaying(true)
  }, [stopTalking])
  const endReplay = useCallback(() => {
    replayHold.current?.()
    replayHold.current = null
    setReplaying(false)
  }, [])

  /** 授業を終える（退出・作り直し）。通信を中断し、先生を黙らせ、アバターも切断する */
  const end = useCallback(() => {
    sessionRef.current?.end()
    sessionRef.current = null
    endReplay()
    stopTalking()
    void avatarRef.current?.disconnect()
    chatBusyRef.current = false
    setChatBusy(false)
    setSlideIndex(-1)
    setLastReply(null)
    setMessages([])
    setCaption(null)
    setClipSrc(null)
    send({ type: 'reset' })
  }, [endReplay, stopTalking, send])

  /** 新しい授業を始める。前の授業が残っていれば終える */
  const begin = useCallback((): LessonSession => {
    end()
    const session = new LessonSession()
    sessionRef.current = session
    send({ type: 'start' })
    return session
  }, [end, send])

  // 画面ごと外れたときは、通信と進行だけ止める（声とアバターは useAvatar が片づける）
  useEffect(() => () => sessionRef.current?.end(), [])

  return {
    avatar, flow, messages, caption, chatBusy, lastReply, setLastReply, slideIndex, setSlideIndex, clipSrc, endClip,
    replaying, startReplay, endReplay, answerMode, setAnswerMode, sessionRef,
    send, begin, end, askTeacher, stopTalking, pauseToListen,
  }
}
