import { useEffect, useRef, useState } from 'react'
import type { useAvatar } from '../hooks/useAvatar'
import type { Phase } from '../lessonFlow'
import { USE_HEYGEN, api } from '../api'
import type { EnvId, Media, Slide } from '../types'
import { BrandMark } from './BrandMark'
import { LessonProgress } from './LessonProgress'
import { UiIcon } from './UiIcon'
import { SlideBoard } from './SlideBoard'

type Avatar = ReturnType<typeof useAvatar>

interface Props {
  avatar: Avatar
  runtimeMode: 'demo' | 'production'
  phase: Phase
  videoSrc: string | null // 授業の映像（できていれば）。前半
  videoSrc2?: string | null // 授業の映像の後半。あれば、前半のあとにつづけて再生する
  videoSample: boolean // デモの固定サンプル映像か
  videoPreparing: boolean // 映像を生成中か
  statusMessage: string | null
  caption: string | null // 先生がいま話している内容（字幕）
  canQuiz: boolean
  heading: { label: string; title: string } // 画面の上に出す教科・学年と題名
  media: Media // video: 映像で見せる / slides: 資料（スライド）で進める
  slides: Slide[]
  slideIndex: number
  onSlideIndex: (index: number) => void
  onVideoEnded: () => void
  replaying: boolean // 授業のあとで「もう一度見る」を押して、映像を見直しているか
  onReplay: () => void
  onReplayEnd: () => void
  onOpenQuiz: () => void
  onStop: () => void // 先生の話を止める（スライドの説明も、そこで止まる）
  onExit: () => void // 別の授業を選びに戻る
  screenShare: number // 資料の授業で、スライドが横幅に占める割合（%）。残りが先生（設定画面の値）
  onOpenSettings: () => void
  env: EnvId // 授業を作った環境。local は、画像の先生（できていれば口の同期の動画）。外部のアバターには接続しない
  talkSrc?: string | null // 先生が話している間だけ、無音でくり返す先生の動画（単元用に作ったもの）。無ければ写真のまま
  clipSrc: string | null // ローカル環境で、いま再生する先生の動画（口の同期つき）
  onClipEnded: () => void
  /** お気に入り（授業の準備が終わってから出す）。null なら出さない */
  favorite: { saved: boolean; busy: boolean; onToggle: () => void } | null
}

const STATUS_TEXT: Record<Phase, string> = {
  idle: '授業を選ぶと、先生が授業を始めます。',
  planning: '先生が授業を考えています…',
  intro: '先生の話を聞いて、結果を予想してみよう。',
  waiting_video: '映像をつくっています。もう少しお待ちください…',
  watching: '映像を見てみよう。',
  explaining: '先生が説明しています。',
  qa: '質問タイムです。わからないことを先生に聞いてみよう。',
  quiz: 'クイズに挑戦中です。',
  finished: '授業は終わりです。まだ質問できます。',
  refused: 'このテーマは扱えません。',
  failed: '授業を準備できませんでした。',
}

/**
 * 授業のメイン画面。「先生」と「授業の映像」は同じ場所に入れ替わって表示される。
 *   先生が導入を話す → 映像に切り替わる → 映像が終わると先生が戻る
 * アバターの <video> は SDK が映像を流し込む先なので、映像表示中も外さず、隠すだけにする。
 */
export function LessonStage({
  avatar,
  runtimeMode,
  phase,
  videoSrc,
  videoSrc2 = null,
  videoSample,
  videoPreparing,
  statusMessage,
  caption,
  canQuiz,
  heading,
  media,
  slides,
  slideIndex,
  onSlideIndex,
  onVideoEnded,
  replaying,
  onReplay,
  onReplayEnd,
  onOpenQuiz,
  onStop,
  onExit,
  screenShare,
  onOpenSettings,
  env,
  talkSrc = null,
  clipSrc,
  onClipEnded,
  favorite,
}: Props) {
  const lessonVideo = useRef<HTMLVideoElement>(null)
  const [portraitFailed, setPortraitFailed] = useState(false) // 先生の画像が設定されていないときは、イラストの先生
  const [talkFailed, setTalkFailed] = useState(false) // 先生の動画が無い・読めないときは、写真のまま
  const talkVideo = useRef<HTMLVideoElement>(null)
  const [part, setPart] = useState(0) // いま流している映像（0: 前半 / 1: 後半）
  const failedSrc = useRef<string | null>(null) // 読み込みに失敗した映像（導入の間に、裏で失敗することがある）
  const { mode, speaking, muted, notice } = avatar

  const isSlides = media === 'slides'
  const showLessonVideo = !isSlides && !!videoSrc && (phase === 'watching' || replaying)
  const canReplay = !!videoSrc && !replaying && (phase === 'explaining' || phase === 'qa' || phase === 'finished')
  const isLocal = env === 'local'
  const photoMode = runtimeMode === 'demo' || isLocal
  const canTalkToAvatar = !photoMode && (mode === 'heygen' || mode === 'connecting')
  const showClip = !!clipSrc && !showLessonVideo // 事前に作った先生の動画（ローカルの台詞のクリップ、授業はじめのあいさつ）

  const talkVisible = !!talkSrc && !talkFailed && !showClip && !showLessonVideo && mode !== 'heygen' // 先生の映像を出す（話していないときは、最初のコマで止める）
  const showTalk = talkVisible && speaking // 話している間だけ動かす
  useEffect(() => setTalkFailed(false), [talkSrc])
  // 話している間だけ動かす（話し終えたら止めて、写真に戻る。ずっと動き続けない）
  useEffect(() => {
    const video = talkVideo.current
    if (!video) return
    if (showTalk) void video.play().catch(() => undefined)
    else {
      video.pause()
      video.currentTime = 0 // 話し終えたら、最初の落ち着いた姿勢に戻す
    }
  }, [showTalk])

  const lessonSrc = part === 1 && videoSrc2 ? videoSrc2 : videoSrc
  // 映像に切り替わったら頭から再生し、先生に戻ったら止める
  useEffect(() => {
    const video = lessonVideo.current
    if (!video) return
    if (showLessonVideo) {
      if (failedSrc.current === lessonSrc) {
        // 見せる前に失敗していた。error は一度しか届かないので、読み込み直す（また失敗すれば error が届き、先生に戻る）
        failedSrc.current = null
        video.load()
      }
      video.currentTime = 0 // 後半に切り替わったときも、頭から
      void video.play().catch(() => undefined) // 自動再生が止められても、操作ボタンで再生できる
    } else {
      video.pause()
      setPart(0) // 途中で閉じても、次は前半から
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 切り替わった瞬間だけ動かす
  }, [showLessonVideo, part])

  const handleEnded = () => {
    setPart(0)
    if (phase === 'watching') onVideoEnded()
    if (replaying) onReplayEnd()
  }
  const handleError = () => {
    failedSrc.current = lessonSrc
    if (showLessonVideo) handleEnded() // 読み込めなかったときも、授業が止まらないよう先生に戻る
  }
  // 前半が終わったら、後半へつづける（後半が無ければ、そこで終わり）。とばす・読み込めないときは、全体を終える
  const handlePartEnded = () => (part === 0 && videoSrc2 ? setPart(1) : handleEnded())

  return (
    <section
      className={'stage' + (isSlides ? ' stage--slides' : ' stage--video')}
      aria-label="授業"
      // スライドと先生の幅の比（fr）。CSS の grid-template-columns が使う
      style={{ '--screen-fr': `${screenShare}fr`, '--teacher-fr': `${100 - screenShare}fr` } as React.CSSProperties}
    >
      <div className="stage__screen">
        {/* 資料の授業: 動画の代わりにスライド。先生は右上に小さく出る */}
        {isSlides && (
          <SlideBoard
            title={heading.title}
            slides={slides}
            index={slideIndex}
            canNavigate={phase === 'qa' || phase === 'finished'}
            onIndex={onSlideIndex}
          />
        )}

        {/* 先生（HeyGen のアバター。使えないときはイラスト）と、先生が話している内容の字幕（先生の真下） */}
        <div className="stage__teacher">
          <video ref={avatar.videoRef} className="stage__avatar" autoPlay playsInline hidden={showLessonVideo || mode !== 'heygen'} />
          {/* ローカル環境: 事前に作った口の同期の動画があれば、それを再生する（先生の映像と入れ替わる） */}
          {showClip && (
            <video
              key={`clip:${clipSrc}`} // あいさつ用と先生の映像は、同じファイルのことがある。キーが重なると、動画が画面に残る
              className="stage__avatar stage__clip"
              src={clipSrc ?? undefined}
              autoPlay
              muted // 声は音声合成で話す（動画の声とは別）
              playsInline
              style={{ objectFit: 'contain', background: '#1c2540' }} // 横長の動画も、切り取らずに全体を見せる
              onEnded={onClipEnded}
              onError={onClipEnded}
            />
          )}
          {talkSrc && !talkFailed && (
            <video
              ref={talkVideo}
              key={`talk:${talkSrc}`}
              className="stage__avatar stage__clip"
              src={`${talkSrc}#t=0.1`}
              loop
              muted
              playsInline
              preload="auto"
              hidden={!talkVisible}
              style={{ objectFit: 'contain', background: '#1c2540', ...(talkVisible ? {} : { display: 'none' }) }}
              onError={() => setTalkFailed(true)}
            />
          )}
          {!showLessonVideo && !showClip && !talkVisible && mode !== 'heygen' && !portraitFailed && (
            <div className={'teacher teacher--portrait' + (speaking ? ' teacher--speaking' : '')}>
              {/* 縦長の写真でも切り取らず全体を見せる。左右の余白は、同じ写真をぼかして埋める */}
              <img className="teacher__portrait-bg" src={api.portraitSrc()} alt="" aria-hidden="true" />
              <img className="teacher__portrait" src={api.portraitSrc()} alt="先生" onError={() => setPortraitFailed(true)} />
            </div>
          )}
          {!showLessonVideo && !showClip && !talkVisible && mode !== 'heygen' && portraitFailed && (
            <div className={'teacher' + (speaking ? ' teacher--speaking' : '')} aria-hidden="true">
              <span className="teacher__avatar"><BrandMark className="teacher__icon" /></span>
              <span className="teacher__name">AI 先生</span>
              <span className="teacher__hint">{phase === 'planning' ? 'あなたの授業を準備しています' : speaking ? '一緒に、ひとつずつ学ぼう' : '気になることは、いつでも聞いてね'}</span>
            </div>
          )}
          {!showLessonVideo && caption && (
            <p className="stage__caption" aria-live="polite">
              {caption}
            </p>
          )}
        </div>

        {/* 授業の映像（先生と入れ替わる） */}
        {videoSrc && (
          <video
            ref={lessonVideo}
            className="stage__lesson"
            src={lessonSrc ?? undefined}
            playsInline
            controls
            aria-label={videoSample ? 'デモ映像（サンプル）' : '授業の映像'}
            hidden={!showLessonVideo}
            onEnded={handlePartEnded}
            onError={handleError}
          />
        )}

      </div>

      {/* 画面の上: 教科・題名・状態のバッジ・別の授業へ */}
      <div className="stage__top">
        <div>
          <span className="stage__subject">{heading.label}</span>
          <h1>{heading.title}</h1>
          <div className="stage__badges">
            {!showLessonVideo && videoPreparing && <span className="badge badge--wait">映像を準備中…</span>}
            {!showLessonVideo && speaking && <span className="badge">話し中</span>}
            {showLessonVideo && <span className="badge badge--video">{videoSample ? 'デモ映像（サンプル）' : '授業の映像'}</span>}
          </div>
        </div>
        <div className="stage__actions">
          {favorite && (
            <button type="button" className={'favorite' + (favorite.saved ? ' favorite--on' : '')} aria-pressed={favorite.saved} disabled={favorite.busy} onClick={favorite.onToggle}>
              <UiIcon name="star" /> {favorite.busy ? '保存中…' : favorite.saved ? 'お気に入り済み' : 'お気に入りに保存'}
            </button>
          )}
          <details className="stage__menu">
            <summary>その他の操作</summary>
            <div className="stage__menu-panel">
              <button type="button" onClick={onOpenSettings}>表示・音声の設定</button>
              <button type="button" onClick={onExit}>別の授業を選ぶ</button>
            </div>
          </details>
        </div>
      </div>

      {/* 画面の下: 字幕・状態・操作 */}
      <div className="stage__bottom">
        <LessonProgress phase={phase} media={media} />
        <p role="status" className="stage__status" aria-live="polite">
          {(phase === 'planning' || phase === 'waiting_video') && <span className="spinner" aria-hidden="true" />}
          {STATUS_TEXT[phase]}
        </p>
        {(phase === 'failed' || phase === 'refused') && (
          <p className="stage__recovery" role="alert">{statusMessage && `${statusMessage} `}{phase === 'failed' ? '通信状況を確認し、別の授業を選んで再度お試しください。' : '別のテーマを選んでお試しください。'}</p>
        )}
        {notice && <p className="notice">{notice}</p>}

        <div className="stage__controls">
        {canQuiz && (
          <button type="button" className="primary" onClick={onOpenQuiz}>
            {phase === 'finished' ? 'もう一度クイズ' : 'クイズに進む'}
          </button>
        )}
        {(phase === 'watching' || replaying) && (
          <button type="button" onClick={handleEnded}>
            映像をとばす
          </button>
        )}
        {canReplay && (
          <button type="button" onClick={onReplay}>
            映像をもう一度見る
          </button>
        )}
        <button type="button" onClick={onStop} disabled={!speaking && !showClip}>
          話を止める
        </button>
        {canTalkToAvatar ? (
          <>
            <button type="button" onClick={() => void avatar.toggleMute()} disabled={mode !== 'heygen'}>
              {muted ? 'マイクをオンにする' : 'マイクをミュート'}
            </button>
            <button type="button" onClick={() => void avatar.disconnect()}>
              アバターを切断
            </button>
          </>
        ) : photoMode || !USE_HEYGEN ? null : (
          <button type="button" onClick={() => void avatar.connect()}>
            アバターに接続
          </button>
        )}
        </div>
      </div>
    </section>
  )
}
