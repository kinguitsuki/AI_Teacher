import { BrandMark } from './BrandMark'
import { UiIcon } from './UiIcon'

export function LearningIntro() {
  return (
    <header className="learning-intro">
      <div className="learning-intro__copy">
        <p className="eyebrow"><span /> あなたのペースで、ひとつずつ。</p>
        <h1>「わからない」が、<br /><em>「わかった！」</em>に変わる。</h1>
        <p className="learning-intro__description">つまずいたところを、映像にして教えてくれる AI の家庭教師。<br />間違えた問題から、あなただけの授業をつくります。</p>
        <a className="intro-link" href="#curriculum">今日の学びを見つける <UiIcon name="arrow" /></a>
      </div>
      <div className="learning-visual" aria-hidden="true">
        <div className="learning-visual__orbit" />
        <span className="visual-spark visual-spark--one">✦</span>
        <span className="visual-spark visual-spark--two">＋</span>
        <div className="learning-visual__card">
          <div className="visual-card__top"><span className="visual-card__dots"><i /><i /><i /></span><span>YOUR LEARNING PARTNER</span></div>
          <div className="visual-card__teacher"><BrandMark /><span>AI 先生</span></div>
          <p>なるほど、そういうことか！</p>
          <div className="visual-card__wave">{[12, 22, 16, 30, 42, 26, 18, 34, 22, 12].map((h, i) => <i key={i} style={{ height: h }} />)}</div>
        </div>
        <span className="visual-label visual-label--question"><UiIcon name="chat" /> どうして？を聞いてみよう</span>
        <span className="visual-label visual-label--answer"><span className="visual-label__check"><UiIcon name="check" /></span> 自分のペースで理解できる</span>
      </div>
    </header>
  )
}
