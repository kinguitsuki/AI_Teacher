// 1 回の授業（始めてから、退出するか次の授業を始めるまで）を表す。
//
// 授業の途中で待つ処理（授業の作成・質問の返答・発話の終わり・ポーリング）は、始めたときのセッションを持っておき、
// 待ったあとに ended を確かめる。終わったセッションの結果を、いまの授業に混ぜないため。
// 授業 ID だけでは見分けられない（作成の POST 中は、まだ ID が無い）ので、オブジェクトそのものを世代の印にする。
export class LessonSession {
  /** サーバーの授業 ID。作成の返答が届くまでは null */
  id: string | null = null
  /** はじめのあいさつを済ませたか */
  greeted = false
  /** 単元テストのときだけ、その単元の ID（成績の記録に使う）。授業ごとに持つので、次の授業へ残らない */
  unitTestId: string | null = null

  readonly #controller = new AbortController()
  readonly #holds = new Map<() => void, Promise<void>>()

  /** 通信に渡す。授業を終えると中断される */
  get signal(): AbortSignal {
    return this.#controller.signal
  }

  get ended(): boolean {
    return this.#controller.signal.aborted
  }

  end(): void {
    this.#controller.abort()
    for (const release of [...this.#holds.keys()]) release()
  }

  /**
   * 授業の進行を止めておく（質問の返答・聞き取り・映像の見直しの間）。戻り値を呼ぶと解除する。
   * 重ねて取れる。すべて解除されるまで、advanceReady() は終わらない。
   */
  hold(): () => void {
    let resolve = () => {}
    const promise = new Promise<void>((r) => (resolve = r))
    const release = () => {
      this.#holds.delete(release)
      resolve()
    }
    this.#holds.set(release, promise)
    return release
  }

  /** 次の段階へ進んでよくなるまで待つ。待っている間に新しく取られた hold も待つ（2 問目の質問など） */
  async advanceReady(): Promise<void> {
    while (this.#holds.size > 0) await Promise.all(this.#holds.values())
  }
}
