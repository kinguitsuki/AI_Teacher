import { useCallback, useRef, useState } from 'react'
import { ApiError, api, setAccessCode, setEnvironment } from './api'
import { AskBar, type MicState } from './components/AskBar'
import { SettingsDialog } from './components/SettingsDialog'
import type { StartRequest } from './components/CurriculumPicker'
import { useSpeechInput } from './hooks/useSpeechInput'
import { loadSettings, saveSettings, type Settings } from './settings'
import { DialoguePanel, type ChatMessage } from './components/DialoguePanel'
import { LessonNotes } from './components/LessonNotes'
import { LessonStage } from './components/LessonStage'
import { QuizDialog } from './components/QuizDialog'
import { BrandMark } from './components/BrandMark'
import { EnvSwitch } from './components/EnvSwitch'
import { loadEnv, saveEnv } from './environment'
import { CurriculumPicker } from './components/CurriculumPicker'
import { useAvatar } from './hooks/useAvatar'
import { useLessonPolling } from './hooks/useLessonPolling'
import { initialFlowState, step, type FlowEvent, type FlowState } from './lessonFlow'
import type { Clip, EnvId, LessonView, Slide } from './types'

const clipSrcFor = (clip: Clip | undefined): string | null => (clip ? api.clipSrc(clip.url) : null)

const errorText = (error: unknown) =>
  error instanceof ApiError ? error.message : '通信に失敗しました。もう一度お試しください。'

export default function App() {
  const [flow, setFlow] = useState<FlowState>(initialFlowState)
  const [view, setView] = useState<LessonView | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [caption, setCaption] = useState<string | null>(null)
  const [chatBusy, setChatBusy] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [quizOpen, setQuizOpen] = useState(false)
  const [chatOpen, setChatOpen] = useState(false)
  const [seenCount, setSeenCount] = useState(0) // 会話パネルを最後に見た時点のメッセージ数
  const [settings, setSettings] = useState<Settings>(() => loadSettings())
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [lastReply, setLastReply] = useState<string | null>(null) // 先生の最新の返答（質問欄の上に出す）
  const [slideIndex, setSlideIndex] = useState(-1) // 資料の授業で、いま出しているスライド（-1 は、はじめの画面）
  const [error, setError] = useState<string | null>(null)
  const [clipSrc, setClipSrc] = useState<string | null>(null) // ローカル環境で、いま再生する先生の動画
  // 授業を作る環境。トップページで授業の前に選ぶ（授業の画面には、切り替えを出さない）
  const [env, setEnv] = useState<EnvId>(() => {
    const saved = loadEnv()
    setEnvironment(saved)
    return saved
  })
  const envRef = useRef<EnvId>(env)
  const chooseEnv = useCallback((next: EnvId) => {
    envRef.current = next
    setEnv(next)
    setEnvironment(next)
    saveEnv(next)
  }, [])

  const flowRef = useRef<FlowState>(initialFlowState)
  const lessonId = useRef<string | null>(null)
  const chatBusyRef = useRef(false)

  // useAvatar は「生徒の声」を受け取る関数を要求し、その関数は avatar を使う。循環を ref で解く
  const avatarRef = useRef<ReturnType<typeof useAvatar> | null>(null)
  // 事前に作った先生の動画（台詞 → 動画）。再生が終わる（または止められる）と、clipDone が呼ばれる
  const clipsRef = useRef<Map<string, Clip>>(new Map())
  const clipDone = useRef<(() => void) | null>(null)

  // 先生が話す。会話の履歴に残し、話している間は字幕（1 文ずつ）を出す
  const speak = useCallback((text: string): Promise<void> => {
    setMessages((m) => [...m, { role: 'teacher', text }])
    const src = envRef.current === 'local' ? clipSrcFor(clipsRef.current.get(text)) : null
    if (src) {
      // 口の同期つきの動画で話す。動画のあいだ、字幕は台詞をそのまま出す
      setCaption(text)
      return new Promise<void>((resolve) => {
        clipDone.current = resolve
        setClipSrc(src)
      }).finally(() => {
        clipDone.current = null
        setClipSrc(null)
        setCaption(null)
      })
    }
    const avatar = avatarRef.current
    if (!avatar) return Promise.resolve()
    return avatar.say(text, setCaption).finally(() => setCaption(null))
  }, [])

  // 資料（スライド）の授業: 先生が 1 枚ずつ説明し、説明に合わせて画面のスライドが切り替わる。
  // 生徒が話しかけたり「話を止める」を押したりしたら、そこで説明をやめる（token で見分ける）。
  const narrationToken = useRef(0)
  const stopTalking = useCallback(() => {
    narrationToken.current += 1
    clipDone.current?.() // 動画で話している途中なら、そこで止める
    avatarRef.current?.interrupt()
  }, [])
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

  // 授業の進行: 状態機械に出来事を渡し、「話すべき文言」が返ったら先生に話させる。
  // 話し終えたら speechEnded を送り、次の段階（映像への切り替え・解説・質問タイム）へ進める。
  const send = useCallback(
    (event: FlowEvent) => {
      const result = step(flowRef.current, event)
      flowRef.current = result.state
      setFlow(result.state)
      if (!result.say) return
      const slides = result.state.view?.lesson?.slides ?? []
      const useSlides = result.explain && result.state.view?.media === 'slides' && slides.length > 0
      void (useSlides ? narrateSlides(slides) : speak(result.say)).then(() => send({ type: 'speechEnded' }))
    },
    [speak, narrateSlides],
  )

  const askTeacher = useCallback(
    async (raw: string) => {
      const message = raw.trim().slice(0, 300)
      const id = lessonId.current
      if (!id || !message || chatBusyRef.current || !flowRef.current.view?.lesson) return

      chatBusyRef.current = true
      setChatBusy(true)
      stopTalking() // 生徒が話しかけたら、先生は話（スライドの説明も）を止めて聞く
      setMessages((m) => [...m, { role: 'student', text: message }])
      try {
        setLastReply(null)
        const { reply } = await api.chat(id, message)
        setLastReply(reply)
        void speak(reply)
      } catch (e) {
        setMessages((m) => [...m, { role: 'teacher', text: errorText(e) }])
        setLastReply(errorText(e))
      } finally {
        chatBusyRef.current = false
        setChatBusy(false)
      }
    },
    [speak, stopTalking],
  )

  const avatar = useAvatar(askTeacher, env)
  avatarRef.current = avatar

  // 声での質問。HeyGen に接続しているときは、アバターのマイク（常時）を使う。それ以外は、ブラウザの音声認識
  const speech = useSpeechInput(
    useCallback((text: string) => void askTeacher(text), [askTeacher]),
    stopTalking,
  )
  const mic: MicState | null =
    avatar.mode === 'heygen'
      ? { kind: 'heygen', active: !avatar.muted, interim: '', error: null, onToggle: () => void avatar.toggleMute() }
      : speech.supported
        ? { kind: 'browser', active: speech.listening, interim: speech.interim, error: speech.error, onToggle: speech.toggle }
        : null

  const onSnapshot = useCallback(
    (latest: LessonView) => {
      clipsRef.current = new Map((latest.clips ?? []).map((c) => [c.text, c]))
      setView(latest)
      send({ type: 'snapshot', view: latest })
    },
    [send],
  )
  const onPollError = useCallback((e: unknown) => setError(errorText(e)), [])
  const poll = useLessonPolling(onSnapshot, onPollError)

  const resetLesson = () => {
    poll.stop()
    stopTalking()
    lessonId.current = null
    setView(null)
    setSlideIndex(-1)
    setLastReply(null)
    setMessages([])
    setCaption(null)
    setQuizOpen(false)
    setChatOpen(false)
    setSeenCount(0)
    send({ type: 'reset' })
  }

  // 会話パネルを開いている間は、新しいメッセージも「見た」ことにする
  const toggleChat = () => {
    setChatOpen((open) => !open)
    setSeenCount(messages.length)
  }
  const unread = chatOpen ? 0 : Math.max(0, messages.length - seenCount)

  const startLesson = async (request: StartRequest) => {
    setError(null)
    resetLesson()
    send({ type: 'start' })
    setSubmitting(true)
    void avatar.connect() // 未接続ならここで接続する（授業の設計と並行して進める）
    try {
      const created =
        'unitId' in request
          ? await api.createLesson(request.unitId)
          : 'mcp' in request
            ? await api.createMcpLesson(request.mcp.itemId, request.mcp.media, request.mcp.purpose)
            : await api.createOriginalLesson(request.original.file, request.original.media, request.original.minutes, request.original.purpose)
      lessonId.current = created.id
      setView(created)
      poll.start(created.id)
    } catch (e) {
      setError(errorText(e))
      send({ type: 'reset' })
    } finally {
      setSubmitting(false)
    }
  }

  const openQuiz = () => {
    stopTalking() // 話している途中なら止める
    setQuizOpen(true)
    send({ type: 'openQuiz' })
  }
  const closeQuiz = () => {
    setQuizOpen(false)
    send({ type: 'quizClosed' })
  }

  const lesson = view?.lesson ?? null
  const quizItems = lesson?.quiz ?? []
  const canQuiz = quizItems.length > 0 && ['explaining', 'qa', 'finished'].includes(flow.phase)
  const videoPreparing = !!lesson && (view?.video_status === 'pending' || view?.video_status === 'generating')

  // 画面は 2 つ: ① テーマを選ぶ画面（idle）② 先生の授業の画面（それ以外）
  const home = flow.phase === 'idle'

  return (
    <main className={'app' + (home ? ' app--home' : ' app--lesson')}>
      {error && (
        <p role="alert" className="notice notice--error notice--dismissible">
          <span>{error}</span>
          <button type="button" className="notice__close" aria-label="メッセージを閉じる" onClick={() => setError(null)}>
            ×
          </button>
        </p>
      )}

      {home ? (
        <>
          <button type="button" className="home__settings" onClick={() => setSettingsOpen(true)}>
            設定
          </button>
          <header className="home__header">
            <span className="home__logo">
              <BrandMark />
            </span>
            <h1>AI 先生</h1>
            <p className="muted">教科と単元を選ぶと、アバターの先生が授業をして、実験や歴史の場面を映像で見せてくれます。</p>
            <ul className="home__chips" aria-label="できること">
              <li>映像で学ぶ</li>
              <li>資料で学ぶ</li>
              <li>声で質問</li>
              <li>弱点を補強</li>
            </ul>
          </header>
          <EnvSwitch value={env} disabled={submitting} onChange={chooseEnv} />
          <CurriculumPicker busy={submitting} onSubmit={startLesson} />
          <details className="access">
            <summary>デモ用アクセスコード（設定されている場合のみ）</summary>
            <p className="muted">
              公開デモで、AI の利用料を守るための合言葉です。サーバー側で設定されているときだけ必要で、
              手元で試すだけなら空のままで使えます。
            </p>
            <input
              type="password"
              aria-label="アクセスコード"
              autoComplete="off"
              onChange={(e) => setAccessCode(e.target.value)}
            />
          </details>
        </>
      ) : (
        <>
          {/* 授業の画面は、動画が全面。会話は右下のボタンから、右のパネルに出す */}
          <LessonStage
            avatar={avatar}
            phase={flow.phase}
            videoSrc={view ? api.videoSrc(view) : null}
            videoPreparing={videoPreparing}
            caption={caption}
            canQuiz={canQuiz}
            heading={{
              label: view?.subject ? [view.subject, view.grade].filter(Boolean).join('・') : '今日の授業',
              title: lesson?.title ?? view?.topic ?? '…',
            }}
            media={view?.media ?? 'video'}
            slides={lesson?.slides ?? []}
            slideIndex={slideIndex}
            onSlideIndex={setSlideIndex}
            onVideoEnded={() => send({ type: 'videoEnded' })}
            onOpenQuiz={openQuiz}
            onStop={stopTalking}
            onExit={resetLesson}
            screenShare={settings.screenShare}
            onOpenSettings={() => setSettingsOpen(true)}
            env={env}
            clipSrc={clipSrc}
            onClipEnded={() => clipDone.current?.()}
          />

          {/* パネルを開かなくても質問できる欄（パネルを開いている間は、パネルの中の入力欄を使う） */}
          {!chatOpen && (
            <AskBar
              enabled={!!lesson}
              busy={chatBusy}
              reply={lastReply}
              unread={unread}
              mic={mic}
              onSend={(text) => void askTeacher(text)}
              onDismissReply={() => {
                setLastReply(null)
                speech.clearError()
              }}
              onOpenChat={toggleChat}
            />
          )}

          {/* 閉じていても外さず hidden にする（入力途中の文字を失わないため） */}
          <aside id="dialogue-panel" className="drawer" aria-label="先生との会話" hidden={!chatOpen}>
            <div className="drawer__bar">
              <h2>先生との会話</h2>
              <button type="button" onClick={toggleChat}>
                閉じる
              </button>
            </div>
            <DialoguePanel
              messages={messages}
              busy={chatBusy}
              enabled={!!lesson}
              voiceActive={avatar.mode === 'heygen'}
              onSend={(text) => void askTeacher(text)}
            />
            <LessonNotes view={view} phase={flow.phase} />
          </aside>

          <QuizDialog
            open={quizOpen}
            items={quizItems}
            onClose={closeQuiz}
            onFinish={(score, total) => send({ type: 'quizFinished', score, total })}
          />
        </>
      )}

      <SettingsDialog
        open={settingsOpen}
        settings={settings}
        onChange={(next) => {
          setSettings(next)
          saveSettings(next)
        }}
        onClose={() => setSettingsOpen(false)}
      />
    </main>
  )
}
