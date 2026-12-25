import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setAccessCode, setEnvironment } from './api'

// 応答の形の確認を通る、最小の授業
const lessonBody = { id: 'x', status: 'planning', video_status: 'pending', lesson: null, references: [], sources: [] }

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
  setAccessCode('')
})

describe('api クライアント', () => {
  it('授業の作成は POST で、JSON を送る', async () => {
    const fetchMock = mockFetch(202, lessonBody)
    await api.createLesson('sci-photosynthesis')

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/lessons')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ unit_id: 'sci-photosynthesis', purpose: 'lesson', env: 'demo' })
    expect(new Headers(init.headers).get('Content-Type')).toBe('application/json')
  })

  it('単元テストは purpose=unit_test で作る', async () => {
    const fetchMock = mockFetch(202, lessonBody)
    await api.createLesson('sci-photosynthesis', 'unit_test')

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(JSON.parse(init.body as string)).toMatchObject({ unit_id: 'sci-photosynthesis', purpose: 'unit_test' })
  })

  it('アクセスコードを設定したときだけ X-Demo-Code を付ける', async () => {
    const fetchMock = mockFetch(200, lessonBody)
    await api.getLesson('a'.repeat(32))
    expect(new Headers((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].headers).has('X-Demo-Code')).toBe(false)

    setAccessCode('s3cret')
    await api.getLesson('a'.repeat(32))
    expect(new Headers((fetchMock.mock.calls[1] as unknown as [string, RequestInit])[1].headers).get('X-Demo-Code')).toBe('s3cret')
  })

  it('サーバーの日本語メッセージをそのままエラーにする', async () => {
    mockFetch(429, { detail: 'リクエストが多すぎます。' })
    await expect(api.avatarSession()).rejects.toMatchObject({ status: 429, message: 'リクエストが多すぎます。' })
  })

  it('422 の検証エラー（配列）は汎用の文言にする。内部の詳細を画面に出さない', async () => {
    mockFetch(422, { detail: [{ loc: ['body', 'unit_id'], msg: 'internal detail' }] })
    const error = await api.createLesson('x').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).message).toBe('入力内容を確認してください。')
  })

  it('MCP 連携: 検索は連携先の ID と検索語だけを送り、授業は結果の ID だけを送る（教材の本文は送らない）', async () => {
    const fetchMock = mockFetch(200, { ...lessonBody, items: [] })
    await api.searchMcp('demo-video', '光合成')
    const [searchUrl, search] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(searchUrl).toBe('/api/mcp/search')
    expect(JSON.parse(search.body as string)).toEqual({ connector_id: 'demo-video', query: '光合成' })

    await api.createMcpLesson('a'.repeat(32), 'slides')
    const [lessonUrl, lesson] = fetchMock.mock.calls[1] as unknown as [string, RequestInit]
    expect(lessonUrl).toBe('/api/mcp-lessons')
    expect(JSON.parse(lesson.body as string)).toEqual({ item_id: 'a'.repeat(32), media: 'slides', purpose: 'lesson', env: 'demo' })
  })

  it('オリジナルの授業: 長さ（分）は指定したときだけ、フォームに入れて送る', async () => {
    const fetchMock = mockFetch(202, lessonBody)
    const file = new File(['x'], 'a.txt')
    await api.createOriginalLesson(file, 'slides', 45)
    await api.createOriginalLesson(file, 'video')
    const [first, second] = fetchMock.mock.calls.map((c) => (c as unknown as [string, RequestInit])[1].body as FormData)
    expect(first.get('minutes')).toBe('45')
    expect(first.get('purpose')).toBe('lesson')
    expect(second.has('minutes')).toBe(false)
  })

  it('目的（弱点の補強・対策テスト）を、授業の作成へ渡す', async () => {
    const fetchMock = mockFetch(202, lessonBody)
    await api.createOriginalLesson(new File(['x'], 'a.png'), 'slides', 30, 'weakness')
    await api.createMcpLesson('a'.repeat(32), 'slides', 'practice')
    const [original, mcp] = fetchMock.mock.calls.map((c) => (c as unknown as [string, RequestInit])[1].body)
    expect((original as FormData).get('purpose')).toBe('weakness')
    expect(JSON.parse(mcp as string)).toMatchObject({ purpose: 'practice' })
  })

  it('動画の URL を組み立てる。動画がなければ null', () => {
    const base = { video_url: null } as never
    expect(api.videoSrc(base)).toBeNull()
    expect(api.videoSrc({ video_url: '/api/lessons/x/video' } as never)).toBe('/api/lessons/x/video?runtime=demo')
  })
})

describe('授業を作る環境', () => {
  it('選んだ環境が、授業の作成とアバターの接続に付く', async () => {
    const calls: [string, RequestInit][] = []
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      calls.push([url, init])
      return new Response(JSON.stringify({ ...lessonBody, mock: true }), { status: 200 })
    })
    setEnvironment('local')
    await api.createLesson('sci-photosynthesis')
    await api.avatarSession()
    setEnvironment('demo')
    expect(JSON.parse(calls[0][1].body as string)).toEqual({ unit_id: 'sci-photosynthesis', purpose: 'lesson', env: 'local' })
    expect(calls[1][0]).toBe('/api/avatar/session?env=local')
  })
})

describe('時間の上限・中断・応答の形', () => {
  const hanging = () => {
    vi.stubGlobal('fetch', (_url: string, init: RequestInit) =>
      new Promise((_resolve, reject) => init.signal?.addEventListener('abort', () => reject(init.signal?.reason))))
  }
  afterEach(() => vi.restoreAllMocks())

  it('応答が返らなければ、時間切れの文言でエラーにする', async () => {
    hanging()
    const timer = new AbortController()
    vi.spyOn(AbortSignal, 'timeout').mockReturnValue(timer.signal)
    const result = api.getLesson('x').catch((e: unknown) => e)
    timer.abort(new DOMException('timeout', 'TimeoutError'))
    const error = await result
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).message).toContain('応答がありませんでした')
  })

  it('呼び出し側が中断したら、AbortError のまま伝える', async () => {
    hanging()
    const abort = new AbortController()
    const result = api.chat('x', 'なぜ？', 'direct', abort.signal)
    abort.abort()
    await expect(result).rejects.toMatchObject({ name: 'AbortError' })
  })

  it('形の合わない応答は、そのまま画面へ渡さずエラーにする', async () => {
    mockFetch(200, { ...lessonBody, lesson: { intro: 'a' } })
    await expect(api.getLesson('x')).rejects.toBeInstanceOf(ApiError)
    mockFetch(200, {})
    await expect(api.chat('x', 'a')).rejects.toBeInstanceOf(ApiError)
  })
})
