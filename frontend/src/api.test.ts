import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setAccessCode } from './api'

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
    const fetchMock = mockFetch(202, { id: 'x' })
    await api.createLesson('sci-photosynthesis')

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/lessons')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ unit_id: 'sci-photosynthesis' })
    expect(new Headers(init.headers).get('Content-Type')).toBe('application/json')
  })

  it('アクセスコードを設定したときだけ X-Demo-Code を付ける', async () => {
    const fetchMock = mockFetch(200, {})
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

  it('動画の URL を組み立てる。動画がなければ null', () => {
    const base = { video_url: null } as never
    expect(api.videoSrc(base)).toBeNull()
    expect(api.videoSrc({ video_url: '/api/lessons/x/video' } as never)).toBe('/api/lessons/x/video')
  })
})
