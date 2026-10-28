import { useCallback, useRef, useState } from 'react'
import { ApiError, api, setAccessCode } from './api'
import { DialoguePanel, type ChatMessage } from './components/DialoguePanel'
import { LessonNotes } from './components/LessonNotes'
import { LessonStage } from './components/LessonStage'
import { QuizDialog } from './components/QuizDialog'
import { TopicForm } from './components/TopicForm'
import { useAvatar } from './hooks/useAvatar'
import { useLessonPolling } from './hooks/useLessonPolling'
import { initialFlowState, step, type FlowEvent, type FlowState } from './lessonFlow'
import type { Grade, LessonView } from './types'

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
  const [error, setError] = useState<string | null>(null)

  const flowRef = useRef<FlowState>(initialFlowState)
  const lessonId = useRef<string | null>(null)
  const chatBusyRef = useRef(false)

  // useAvatar は「生徒の声」を受け取る関数を要求し、その関数は avatar を使う。循環を ref で解く
  const avatarRef = useRef<ReturnType<typeof useAvatar> | null>(null)

  // 先生が話す。会話の履歴に残し、話している間は字幕（1 文ずつ）を出す
  const speak = useCallback((text: string): Promise<void> => {
    setMessages((m) => [...m, { role: 'teacher', text }])
    const avatar = avatarRef.current
    if (!avatar) return Promise.resolve()
    return avatar.say(text, setCaption).finally(() => setCaption(null))
  }, [])

  // 授業の進行: 状態機械に出来事を渡し、「話すべき文言」が返ったら先生に話させる。
  // 話し終えたら speechEnded を送り、次の段階（映像への切り替え・解説・質問タイム）へ進める。
  const send = useCallback(
    (event: FlowEvent) => {
      const result = step(flowRef.current, event)
      flowRef.current = result.state
      setFlow(result.state)
      if (result.say) void speak(result.say).then(() => send({ type: 'speechEnded' }))
    },
    [speak],
  )

  const askTeacher = useCallback(
    async (raw: string) => {
      const message = raw.trim().slice(0, 300)
      const id = lessonId.current
      if (!id || !message || chatBusyRef.current || !flowRef.current.view?.lesson) return

      chatBusyRef.current = true
      setChatBusy(true)
      avatarRef.current?.interrupt() // 生徒が話しかけたら、先生は話を止めて聞く
      setMessages((m) => [...m, { role: 'student', text: message }])
      try {
        const { reply } = await api.chat(id, message)
        void speak(reply)
      } catch (e) {
        setMessages((m) => [...m, { role: 'teacher', text: errorText(e) }])
      } finally {
        chatBusyRef.current = false
        setChatBusy(false)
      }
    },
    [speak],
  )

  const avatar = useAvatar(askTeacher)
  avatarRef.current = avatar

  const onSnapshot = useCallback(
    (latest: LessonView) => {
      setView(latest)
      send({ type: 'snapshot', view: latest })
    },
    [send],
  )
  const onPollError = useCallback((e: unknown) => setError(errorText(e)), [])
  const poll = useLessonPolling(onSnapshot, onPollError)

  const resetLesson = () => {
    poll.stop()
    avatar.interrupt()
    lessonId.current = null
    setView(null)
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

  const startLesson = async (topic: string, grade: Grade) => {
    setError(null)
    resetLesson()
    send({ type: 'start' })
    setSubmitting(true)
    void avatar.connect() // 未接続ならここで接続する（授業の設計と並行して進める）
    try {
      const created = await api.createLesson(topic, grade)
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
    avatar.interrupt() // 話している途中なら止める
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
    <main className={'app' + (home ? ' app--home' : '')}>
      {error && (
        <p role="alert" className="notice notice--error">
          {error}
        </p>
      )}

      {home ? (
        <>
          <header className="home__header">
            <h1>AI 先生</h1>
            <p className="muted">テーマを選ぶと、アバターの先生が授業をして、実験や歴史の場面を映像で見せてくれます。</p>
          </header>
          <TopicForm busy={submitting} onSubmit={startLesson} />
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
          <section className="card lesson-header">
            <div>
              <span className="muted">今日のテーマ</span>
              <h2>{lesson?.title ?? view?.topic ?? '…'}</h2>
            </div>
            <div className="lesson-header__actions">
              <button
                type="button"
                aria-expanded={chatOpen}
                aria-controls="dialogue-panel"
                onClick={toggleChat}
              >
                {chatOpen ? '会話を閉じる' : '会話を開く'}
                {unread > 0 && (
                  <span className="count" aria-label={`未読 ${unread} 件`}>
                    {unread}
                  </span>
                )}
              </button>
              <button type="button" onClick={resetLesson}>
                別のテーマにする
              </button>
            </div>
          </section>

          <div className={'layout' + (chatOpen ? ' layout--with-chat' : '')}>
            <div className="layout__main">
              <LessonStage
                avatar={avatar}
                phase={flow.phase}
                videoSrc={view ? api.videoSrc(view) : null}
                videoPreparing={videoPreparing}
                caption={caption}
                canQuiz={canQuiz}
                onVideoEnded={() => send({ type: 'videoEnded' })}
                onOpenQuiz={openQuiz}
              />
              <LessonNotes view={view} phase={flow.phase} />
            </div>
            {/* 閉じていても外さず hidden にする（入力途中の文字を失わないため） */}
            <div id="dialogue-panel" hidden={!chatOpen}>
              <DialoguePanel
                messages={messages}
                busy={chatBusy}
                enabled={!!lesson}
                voiceActive={avatar.mode === 'heygen'}
                onSend={(text) => void askTeacher(text)}
              />
            </div>
          </div>

          <QuizDialog
            open={quizOpen}
            items={quizItems}
            onClose={closeQuiz}
            onFinish={(score, total) => send({ type: 'quizFinished', score, total })}
          />
        </>
      )}
    </main>
  )
}
