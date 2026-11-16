import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api, setAccessCode, setEnvironment, setRuntimeMode } from './api'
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
import { UiIcon } from './components/UiIcon'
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
  const chatDialog = useRef<HTMLDialogElement>(null)
  const [seenCount, setSeenCount] = useState(0) // 会話パネルを最後に見た時点のメッセージ数
  const [settings, setSettings] = useState<Settings>(() => loadSettings())
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [runtime, setRuntime] = useState<'demo' | 'production'>('demo')
  const [lastReply, setLastReply] = useState<string | null>(null) // 先生の最新の返答（質問欄の上に出す）
  const [slideIndex, setSlideIndex] = useState(-1) // 資料の授業で、いま出しているスライド（-1 は、はじめの画面）
  const [error, setError] = useState<string | null>(null)
  const [clipSrc, setClipSrc] = useState<string | null>(null) // ローカル環境で、いま再生する先生の動画
  useEffect(() => {
    const dialog = chatDialog.current
    if (!dialog) return
    if (chatOpen && !dialog.open) dialog.showModal()
    if (!chatOpen && dialog.open) {
      dialog.close()
      document.querySelector<HTMLButtonElement>('.chat-fab')?.focus()
    }
  }, [chatOpen])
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
    <main className={'app' + (home ? ' app--home' : ' app--lesson') + (chatOpen ? ' app--chat-open' : '')}>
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
          <a className="skip-link" href="#curriculum">授業の選択へスキップ</a>
          <header className="home-nav">
            <a className="home-brand" href="./" aria-label="AI先生 ホーム">
              <span className="home__logo"><BrandMark /></span>
              <span>AI 先生<small>学ぶって、おもしろい。</small></span>
            </a>
            <div className="home-nav__right">
              <span className="home-nav__label"><UiIcon name="book" /> あなたの学びの教室</span>
              <button type="button" className={'runtime-chip runtime-chip--' + runtime} onClick={() => setSettingsOpen(true)} aria-label={`利用モード: ${runtime === 'demo' ? 'デモ環境' : '本番環境'}。設定を開く`}>
                <span aria-hidden="true" />{runtime === 'demo' ? 'デモ環境' : '本番環境'}
              </button>
              <button type="button" className="home__settings" onClick={() => setSettingsOpen(true)}>
                <UiIcon name="settings" /> 設定
              </button>
            </div>
          </header>
          {runtime === 'production' && (
            <p className="runtime-notice" role="status">
              本番環境を使用中です。授業の生成にはAPI利用料が発生する場合があります。
              <a href="#access-settings">アクセスコードと環境を確認</a>
            </p>
          )}
          <CurriculumPicker key={runtime} busy={submitting} onSubmit={startLesson} />
          <footer className="home-footer">
            <span><BrandMark /> 好奇心から、はじめよう。</span>
            <details id="access-settings" key={runtime} className="access" open={runtime === 'production' ? true : undefined}>
              <summary>{runtime === 'demo' ? 'デモ環境（API消費なし）' : '本番環境'} ・利用設定</summary>
              <div className="access__body">
                <EnvSwitch key={runtime} value={env} disabled={submitting} onChange={chooseEnv} />
                <label htmlFor="access-code">アクセスコード <span className="muted">（必要な場合のみ）</span></label>
                <input id="access-code" type="password" autoComplete="off" placeholder="コードを入力" onChange={(e) => setAccessCode(e.target.value)} />
                <p className="muted">案内されたコードがある場合に入力してください。</p>
              </div>
            </details>
          </footer>
        </>
      ) : (
        <>
          {/* 授業の画面は、動画が全面。会話は右下のボタンから、右のパネルに出す */}
          <LessonStage
            avatar={avatar}
            phase={flow.phase}
            videoSrc={view ? api.videoSrc(view) : null}
            videoPreparing={videoPreparing}
            statusMessage={view?.message ?? null}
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
          <AskBar
            hidden={chatOpen}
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

          {/* 閉じてもマウントを保って下書きを残す。dialog がフォーカスと Escape を管理する。 */}
          <dialog
            ref={chatDialog}
            id="dialogue-panel"
            className="drawer"
            aria-labelledby="dialogue-title"
            onCancel={(event) => {
              event.preventDefault()
              toggleChat()
            }}
          >
            <div className="drawer__bar">
              <h2 id="dialogue-title">先生との会話</h2>
              <button type="button" autoFocus onClick={toggleChat}>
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
          </dialog>

          <QuizDialog
            open={quizOpen}
            items={quizItems}
            onClose={closeQuiz}
            onFinish={(score, total) => send({ type: 'quizFinished', score, total })}
          />
        </>
      )}

      <SettingsDialog
        runtimeMode={runtime}
        runtimeDisabled={!home || submitting}
        onRuntimeMode={(mode) => {
          setRuntimeMode(mode)
          setRuntime(mode)
          chooseEnv('demo')
          void avatar.disconnect()
        }}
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
