import { useEffect, useRef, useState } from 'react'
import type { useAvatar } from '../hooks/useAvatar'
import type { Phase } from '../lessonFlow'

type Avatar = ReturnType<typeof useAvatar>

interface Props {
  avatar: Avatar
  phase: Phase
  videoSrc: string | null // 授業の映像（できていれば）
  videoPreparing: boolean // 映像を生成中か
  caption: string | null // 先生がいま話している内容（字幕）
  canQuiz: boolean
  onVideoEnded: () => void
  onOpenQuiz: () => void
}

const STATUS_TEXT: Record<Phase, string> = {
  idle: 'テーマを決めると、先生が授業を始めます。',
  planning: '先生が授業を考えています…',
  intro: '先生の話を聞いて、結果を予想してみよう。',
  waiting_video: '映像をつくっています。もう少しお待ちください…',
  watching: '映像を見てみよう。',
  explaining: '先生が解説しています。',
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
export function LessonStage({ avatar, phase, videoSrc, videoPreparing, caption, canQuiz, onVideoEnded, onOpenQuiz }: Props) {
  const lessonVideo = useRef<HTMLVideoElement>(null)
  const [replay, setReplay] = useState(false) // 授業のあとで「もう一度見る」ための表示切り替え
  const { mode, speaking, muted, notice } = avatar

  const showLessonVideo = !!videoSrc && (phase === 'watching' || replay)
  const canReplay = !!videoSrc && (phase === 'explaining' || phase === 'qa' || phase === 'finished')
  const canTalkToAvatar = mode === 'heygen' || mode === 'connecting'

  // 映像に切り替わったら頭から再生し、先生に戻ったら止める
  useEffect(() => {
    const video = lessonVideo.current
    if (!video) return
    if (showLessonVideo) {
      video.currentTime = 0
      void video.play().catch(() => undefined) // 自動再生が止められても、操作ボタンで再生できる
    } else {
      video.pause()
    }
  }, [showLessonVideo])

  const handleEnded = () => {
    if (phase === 'watching') onVideoEnded()
    setReplay(false)
  }

  return (
    <section className="card stage" aria-label="授業">
      <div className="stage__screen">
        {/* 先生（HeyGen のアバター。使えないときはイラスト） */}
        <video ref={avatar.videoRef} className="stage__avatar" autoPlay playsInline hidden={showLessonVideo || mode !== 'heygen'} />
        {!showLessonVideo && mode !== 'heygen' && (
          <div className={'teacher' + (speaking ? ' teacher--speaking' : '')} aria-hidden="true">
            <span>先生</span>
          </div>
        )}

        {/* 授業の映像（先生と入れ替わる） */}
        {videoSrc && (
          <video
            ref={lessonVideo}
            className="stage__lesson"
            src={videoSrc}
            controls
            playsInline
            hidden={!showLessonVideo}
            onEnded={handleEnded}
            onError={handleEnded} // 読み込めなかったときも、授業が止まらないよう先生に戻る
          />
        )}

        {!showLessonVideo && videoPreparing && <span className="badge badge--wait">映像を準備中…</span>}
        {!showLessonVideo && speaking && <span className="badge">話し中</span>}
        {showLessonVideo && <span className="badge badge--video">授業の映像</span>}
        {!showLessonVideo && caption && (
          <p className="stage__caption" aria-live="polite">
            {caption}
          </p>
        )}
      </div>

      <p role="status" className="muted stage__status">
        {STATUS_TEXT[phase]}
      </p>
      {notice && <p className="notice">{notice}</p>}

      <div className="stage__controls">
        {canQuiz && (
          <button type="button" className="primary" onClick={onOpenQuiz}>
            {phase === 'finished' ? 'もう一度クイズ' : 'クイズに進む'}
          </button>
        )}
        {phase === 'watching' && (
          <button type="button" onClick={handleEnded}>
            映像をとばす
          </button>
        )}
        {canReplay && (
          <button type="button" onClick={() => setReplay(true)}>
            映像をもう一度見る
          </button>
        )}
        <button type="button" onClick={avatar.interrupt} disabled={!speaking}>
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
        ) : (
          <button type="button" onClick={() => void avatar.connect()}>
            アバターに接続
          </button>
        )}
      </div>
    </section>
  )
}
