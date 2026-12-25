import { Component, type ErrorInfo, type ReactNode } from 'react'

/** 描画中の想定外のエラーで、画面が真っ白にならないようにする。詳細はコンソールだけに出し、画面には定型文を出す。 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('画面の表示中にエラーが起きました', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <main className="app">
        <section className="card" role="alert">
          <h1>画面を表示できませんでした</h1>
          <p>お手数ですが、もう一度読み込んでください。間違いノートやお気に入りの授業は、このブラウザに残っています。</p>
          <button type="button" className="primary" onClick={() => window.location.reload()}>
            読み込み直す
          </button>
        </section>
      </main>
    )
  }
}
