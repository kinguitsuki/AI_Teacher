import { useCallback, useEffect, useRef, useState } from 'react'
import { api, setAccessCode, setEnvironment, setRuntimeMode } from './api'
import { AskBar, type MicState } from './components/AskBar'
import { AdminPanel } from './components/AdminPanel'
import { SettingsDialog } from './components/SettingsDialog'
import type { StartRequest } from './components/CurriculumPicker'
import { useSpeechInput } from './hooks/useSpeechInput'
import { loadSettings, saveSettings, type Settings } from './settings'
import { DialoguePanel } from './components/DialoguePanel'
import { LessonNotes } from './components/LessonNotes'
import { LessonStage } from './components/LessonStage'
import { QuizDialog } from './components/QuizDialog'
import { BrandMark } from './components/BrandMark'
import { UiIcon } from './components/UiIcon'
import { EnvSwitch } from './components/EnvSwitch'
import { loadEnv, saveEnv } from './environment'
import { CurriculumPicker } from './components/CurriculumPicker'
import { LearningStats } from './components/LearningStats'
import { NotebookPanel } from './components/NotebookPanel'
import { applyResults, loadNotebook, saveNotebook, toQuizItems, toRequestItems, type NotebookEntry } from './notebook'
import type { LibraryVideoSet } from './api'
import { SavedLimitError, VIDEO_MAX_BYTES, browserStore, saveLesson, toRestoreBody, type SavedLesson, type SavedStore } from './savedLessons'
import { loadHistory, recordScore, saveHistory, type UnitHistory } from './testHistory'
import { errorText, useLessonFlow } from './hooks/useLessonFlow'
import { useLessonPolling } from './hooks/useLessonPolling'
import { withoutVideo } from './lessonFlow'
import type { EnvId, LessonView, QuizItem } from './types'

export default function App() {
  const [view, setView] = useState<LessonView | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [quizOpen, setQuizOpen] = useState(false)
  const [chatOpen, setChatOpen] = useState(false)
  const chatDialog = useRef<HTMLDialogElement>(null)
  const [seenCount, setSeenCount] = useState(0) // 会話パネルを最後に見た時点のメッセージ数
  const [settings, setSettings] = useState<Settings>(() => loadSettings())
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [adminOpen, setAdminOpen] = useState(false)
  const [runtime, setRuntime] = useState<'demo' | 'production'>('demo')
  const [error, setError] = useState<string | null>(null)
  // 間違いノート（このブラウザにだけ保存）。補強授業のあとの再テストは、ノートの問題そのもの（retest）を出す
  const [notebook, setNotebook] = useState<NotebookEntry[]>(() => loadNotebook())
  const notebookRef = useRef(notebook)
  const [retest, setRetest] = useState<QuizItem[] | null>(null)
  // 単元テストの成績（このブラウザにだけ保存）
  const [unitHistory, setUnitHistory] = useState<UnitHistory>(() => loadHistory())
  const updateNotebook = (next: NotebookEntry[]) => {
    notebookRef.current = next
    setNotebook(next)
    saveNotebook(next)
  }
  // お気に入りの授業（内容と映像。このブラウザの IndexedDB にだけ保存）。IndexedDB が使えない環境では、保存先は null
  const savedStore = useRef<SavedStore | null | undefined>(undefined)
  const getSavedStore = () => (savedStore.current === undefined ? (savedStore.current = browserStore()) : savedStore.current)
  const [saved, setSaved] = useState<SavedLesson[]>([])
  const [favoriteBusy, setFavoriteBusy] = useState(false)
  const [favoriteKey, setFavoriteKey] = useState<string | null>(null) // 保存した授業を開いているときの、その保存の id
  const localVideo = useRef<string | null>(null) // 保存してあった映像の blob: URL（サーバーの映像の代わりに再生する）
  const localVideo2 = useRef<string | null>(null) // 保存してあった映像の後半
  const refreshSaved = useCallback(async () => {
    try {
      setSaved((await getSavedStore()?.list()) ?? [])
    } catch {
      setSaved([])
    }
  }, [])
  useEffect(() => void refreshSaved(), [refreshSaved])
  useEffect(() => {
    const dialog = chatDialog.current
    if (!dialog) return
    const desktop = window.matchMedia('(min-width: 1100px)')
    const syncDialog = () => {
      if (chatOpen) {
        const shouldBeModal = !desktop.matches
        if (dialog.open && dialog.matches(':modal') !== shouldBeModal) dialog.close()
        if (!dialog.open) {
          if (shouldBeModal) dialog.showModal()
          else dialog.show()
        }
      } else if (dialog.open) {
        dialog.close()
        document.querySelector<HTMLButtonElement>('.chat-fab')?.focus()
      }
    }
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && dialog.open && !dialog.matches(':modal')) {
        event.preventDefault()
        setChatOpen(false)
      }
    }
    syncDialog()
    desktop.addEventListener('change', syncDialog)
    window.addEventListener('keydown', onEscape)
    return () => {
      desktop.removeEventListener('change', syncDialog)
      window.removeEventListener('keydown', onEscape)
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

  // 授業の進行（先生の発話・質問・映像の見直し）。授業ごとのセッションも、ここが持つ
  const lessonFlow = useLessonFlow(env, runtime)
  const { avatar, flow, messages, caption, chatBusy, lastReply, setLastReply, slideIndex, setSlideIndex, clipSrc, replaying, send, askTeacher, stopTalking } = lessonFlow

  // 声での質問。HeyGen に接続しているときは、アバターのマイク（常時）を使う。それ以外は、ブラウザの音声認識
  const speech = useSpeechInput(
    useCallback((text: string) => void askTeacher(text), [askTeacher]),
    lessonFlow.pauseToListen, // 先生の声を拾わないよう、話を止めてから聞き始める
  )
  const mic: MicState | null =
    avatar.mode === 'heygen'
      ? { kind: 'heygen', active: !avatar.muted, interim: '', error: null, onToggle: () => void avatar.toggleMute() }
      : speech.supported
        ? { kind: 'browser', active: speech.listening, interim: speech.interim, error: speech.error, onToggle: speech.toggle }
        : null

  const onSnapshot = useCallback(
    (latest: LessonView) => {
      // 保存してあった映像があれば、サーバーの映像の代わりにそれを使う（サーバーは映像を作り直さない）
      const patched = localVideo.current
        ? { ...latest, video_status: 'ready' as const, video_url: localVideo.current, video2_url: localVideo2.current }
        : latest
      setView(patched)
      send({ type: 'snapshot', view: patched })
    },
    [send],
  )
  // 状況を取れなくなったら、待ち続けない。台本ができていれば映像なしで進め、なければ失敗の画面にする
  const onPollError = useCallback(
    (e: unknown) => {
      setError(errorText(e))
      setView((v) => v && withoutVideo(v))
      send({ type: 'pollFailed' })
    },
    [send],
  )
  const poll = useLessonPolling(onSnapshot, onPollError)

  const resetLesson = () => {
    poll.stop()
    speech.stop()
    lessonFlow.end() // 通信の中断・発話の停止・アバターの切断
    setSubmitting(false)
    setRetest(null)
    if (localVideo.current) URL.revokeObjectURL(localVideo.current)
    if (localVideo2.current) URL.revokeObjectURL(localVideo2.current)
    localVideo.current = null
    localVideo2.current = null
    setFavoriteKey(null)
    setView(null)
    setQuizOpen(false)
    setChatOpen(false)
    setSeenCount(0)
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
    const session = lessonFlow.begin()
    const { signal } = session
    setSubmitting(true)
    void avatar.connect() // 未接続ならここで接続する（授業の設計と並行して進める）
    if ('notebook' in request) setRetest(toQuizItems(request.notebook)) // 授業のあとの再テストに使う（resetLesson のあとに置く）
    try {
      let created: LessonView
      if ('saved' in request) {
        // お気に入りの授業を見返す: 内容をサーバーへ登録し直す。映像は、このブラウザに保存してあるものを再生する
        created = await api.restoreSavedLesson(toRestoreBody(request.saved, envRef.current), signal)
        if (session.ended) return
        if (request.saved.video) localVideo.current = URL.createObjectURL(request.saved.video)
        if (request.saved.video && request.saved.video2) localVideo2.current = URL.createObjectURL(request.saved.video2)
        setFavoriteKey(request.saved.id)
      } else if ('notebook' in request) {
        created = await api.createNotebookLesson(toRequestItems(request.notebook), request.media, signal)
      } else if ('unitId' in request) {
        created = await api.createLesson(request.unitId, request.purpose ?? 'lesson', signal)
        session.unitTestId = request.purpose === 'unit_test' ? request.unitId : null
      } else if ('mcp' in request) {
        created = await api.createMcpLesson(request.mcp.itemId, request.mcp.media, request.mcp.purpose, signal)
      } else {
        created = await api.createOriginalLesson(request.original.file, request.original.media, request.original.minutes, request.original.purpose, request.original.focus, signal)
      }
      if (session.ended) return // 作成を待つ間に退出した。サーバーの授業は残るが、画面とポーリングは始めない
      session.id = created.id
      setView(created)
      if (created.status !== 'planning') onSnapshot(created) // 保存済みの授業は、すぐ完成で返る。「考えています」の画面を挟まない
      poll.start(created.id)
    } catch (e) {
      if (session.ended) return
      resetLesson()
      setError(errorText(e))
    } finally {
      if (!session.ended) setSubmitting(false) // 退出したあとなら、次の授業の「準備中」を消さない
    }
  }

  // お気に入り: 授業の準備が終わってから、保存・解除できる。保存済みなら解除する
  const favoriteId = favoriteKey ?? view?.id ?? null
  const toggleFavorite = async () => {
    const store = getSavedStore()
    if (!store || !view || !favoriteId || favoriteBusy) return
    setFavoriteBusy(true)
    try {
      if (saved.some((s) => s.id === favoriteId)) {
        await store.remove(favoriteId)
      } else {
        const src = api.videoSrc(view)
        const src2 = api.videoSrc2(view)
        await saveLesson(
          store,
          favoriteId,
          view,
          () => api.downloadVideo(src ?? ''),
          Date.now(),
          () => api.downloadVideo(src2 ?? ''),
        )
      }
      await refreshSaved()
    } catch (e) {
      setError(e instanceof SavedLimitError ? e.message : '保存できませんでした。ブラウザの空き容量を確認してください。')
    } finally {
      setFavoriteBusy(false)
    }
  }
  // お気に入りの映像を、保管庫の映像に入れ替える（前半・後半の両方）。授業の内容は、そのまま
  const replaceSavedVideo = async (item: SavedLesson, set: LibraryVideoSet) => {
    const store = getSavedStore()
    if (!store) throw new Error('store')
    const get = async (part: 1 | 2) => {
      const blob = await api.downloadVideo(api.libraryVideoUrl(set.id, part))
      if (blob.size === 0 || blob.size > VIDEO_MAX_BYTES) throw new Error('size')
      return blob
    }
    const video = await get(1)
    const video2 = set.has_video2 ? await get(2) : null
    await store.put({ ...item, video, video2 })
    await refreshSaved()
  }
  const removeSaved = async (item: SavedLesson) => {
    try {
      await getSavedStore()?.remove(item.id)
      await refreshSaved()
    } catch {
      setError('削除できませんでした。')
    }
  }

  // クイズを解き終えたら、結果をノートに反映する（間違い → 加える / 正解 → ノートにあれば外す）
  const onQuizFinish = (score: number, total: number, answers: (number | null)[]) => {
    send({ type: 'quizFinished', score, total })
    const unitId = lessonFlow.sessionRef.current?.unitTestId
    if (view?.purpose === 'unit_test' && unitId) {
      const next = recordScore(unitHistory, unitId, score, total, Date.now())
      setUnitHistory(next)
      saveHistory(next)
    }
    updateNotebook(applyResults(notebookRef.current, view?.lesson?.title ?? view?.topic ?? '', quizItems, answers, Date.now()))
  }

  // 単元テスト: 要点の確認が終わったら、テストを自動で開く。自分で開いたときも含めて、授業ごとに 1 回だけ（閉じたあとに開き直さない）
  const autoQuizFor = useRef<string | null>(null)
  const openQuiz = () => {
    autoQuizFor.current = view?.id ?? null
    stopTalking() // 話している途中なら止める
    setQuizOpen(true)
    send({ type: 'openQuiz' })
    lessonFlow.endReplay() // 映像を見直している途中なら、閉じる
  }
  const closeQuiz = () => {
    setQuizOpen(false)
    send({ type: 'quizClosed' })
  }

  const lesson = view?.lesson ?? null
  const quizItems = retest ?? lesson?.quiz ?? []
  const canQuiz = quizItems.length > 0 && ['explaining', 'qa', 'finished'].includes(flow.phase)
  useEffect(() => {
    if (view?.purpose !== 'unit_test' || flow.phase !== 'qa' || flow.quizCompleted || quizOpen || !canQuiz) return
    if (autoQuizFor.current === view.id) return
    openQuiz()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- フェーズが qa になった瞬間だけ判断したい
  }, [flow.phase])
  const videoPreparing = !!lesson && (view?.video_status === 'pending' || view?.video_status === 'generating')
  const askBlockedReason = quizOpen
    ? 'クイズを閉じると会話できます'
    : flow.phase === 'watching' || replaying
      ? '映像が終わると会話できます'
      : null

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
          <CurriculumPicker key={runtime} busy={submitting} pdfSupported={runtime === 'production' && env === 'demo'} onSubmit={startLesson}
            history={unitHistory}
            saved={saved}
            savedAvailable={getSavedStore() !== null}
            onRemoveSaved={(item) => void removeSaved(item)}
            onReplaceVideo={replaceSavedVideo}
            notebook={<><LearningStats history={unitHistory} notebookCount={notebook.length} /><NotebookPanel entries={notebook} busy={submitting} onStart={(picked, media) => void startLesson({ notebook: picked, media })} onClear={() => updateNotebook([])} /></>}
          />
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
            runtimeMode={runtime}
            phase={flow.phase}
            videoSrc={view ? api.videoSrc(view) : null}
            videoSrc2={view ? api.videoSrc2(view) : null}
            videoSample={!!view?.demo_local_ai}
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
            replaying={replaying}
            onReplay={lessonFlow.startReplay}
            onReplayEnd={lessonFlow.endReplay}
            onOpenQuiz={openQuiz}
            onStop={stopTalking}
            onExit={resetLesson}
            screenShare={settings.screenShare}
            onOpenSettings={() => setSettingsOpen(true)}
            env={env}
            talkSrc={runtime === 'production' && env !== 'local' && view?.id ? api.teacherVideoSrc(view.id) : null}
            clipSrc={clipSrc}
            onClipEnded={lessonFlow.endClip}
            favorite={
              view?.status === 'ready' && getSavedStore()
                ? { saved: saved.some((s) => s.id === favoriteId), busy: favoriteBusy, onToggle: () => void toggleFavorite() }
                : null
            }
          />

          {/* 先生との1:1の会話欄。隣のボタンで履歴を開く。 */}
          <AskBar
            enabled={!!lesson}
            blockedReason={askBlockedReason}
            busy={chatBusy}
            reply={lastReply}
            unread={unread}
            historyOpen={chatOpen}
            mic={mic}
            answerMode={lessonFlow.answerMode}
            onAnswerMode={lessonFlow.setAnswerMode}
            onReveal={() => void askTeacher('答えを教えてください', 'direct')}
            onSend={(text) => void askTeacher(text)}
            onDismissReply={() => {
              setLastReply(null)
              speech.clearError()
            }}
            onOpenChat={toggleChat}
          />

          {/* 履歴は閲覧用。広い画面では授業と会話欄を操作しながら見られる。 */}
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
              <h2 id="dialogue-title">過去の会話</h2>
              <button type="button" autoFocus onClick={toggleChat}>
                閉じる
              </button>
            </div>
            <DialoguePanel
              messages={messages}
              busy={chatBusy}
            />
            <LessonNotes view={view} phase={flow.phase} />
          </dialog>

          <QuizDialog
            open={quizOpen}
            items={quizItems}
            onClose={closeQuiz}
            onFinish={onQuizFinish}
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
        onOpenAdmin={() => {
          setSettingsOpen(false)
          setAdminOpen(true)
        }}
      />

      {/* 管理画面（運営者向け）。授業の状態を残したまま、全画面で重ねて出す */}
      {adminOpen && <AdminPanel onClose={() => setAdminOpen(false)} />}
    </main>
  )
}
