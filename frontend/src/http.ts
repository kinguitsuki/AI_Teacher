// fetch に、時間の上限と、呼び出し側からの中断を付ける。応答が返らないサーバーを待ち続けないため。

export const DEFAULT_TIMEOUT_MS = 30_000

export function withTimeout(timeoutMs: number, signal?: AbortSignal | null): AbortSignal {
  const timeout = AbortSignal.timeout(timeoutMs)
  return signal ? AbortSignal.any([signal, timeout]) : timeout
}

/** 時間切れか（呼び出し側が自分で中断したときは false） */
export const isTimeout = (error: unknown): boolean => error instanceof DOMException && error.name === 'TimeoutError'
