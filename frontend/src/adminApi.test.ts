import { afterEach, describe, expect, it, vi } from 'vitest'
import { AdminError, adminApi } from './adminApi'

function stubFetch(status: number, body: unknown = []) {
  const fn = vi.fn().mockResolvedValue(new Response(status === 204 ? null : JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('管理 API', () => {
  it('Bearer トークンと本番モードのヘッダーを付けて呼ぶ', async () => {
    const fn = stubFetch(200, [])
    await adminApi.units('secret')
    const [url, init] = fn.mock.calls[0]
    expect(url).toBe('/api/admin/units')
    const headers = init.headers as Headers
    expect(headers.get('Authorization')).toBe('Bearer secret')
    expect(headers.get('X-Runtime-Mode')).toBe('production')
  })

  it('作成の依頼は、対象と force を JSON で送る', async () => {
    const fn = stubFetch(202, { started: true })
    await adminApi.generate('t', 'math-1', ['lesson', 'speech'], true)
    const [url, init] = fn.mock.calls[0]
    expect(url).toBe('/api/admin/units/math-1/generate')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ targets: ['lesson', 'speech'], force: true })
  })

  it('404 は「管理機能が無効」、401 は「トークンが正しくありません」、409 は作成中', async () => {
    stubFetch(404)
    await expect(adminApi.units('x')).rejects.toMatchObject({ status: 404, message: expect.stringContaining('ADMIN_TOKEN') })
    stubFetch(401)
    await expect(adminApi.units('x')).rejects.toThrow('トークンが正しくありません')
    stubFetch(409)
    await expect(adminApi.generate('x', 'u', ['video'], false)).rejects.toBeInstanceOf(AdminError)
  })

  it('削除は DELETE で、204 を成功として扱う', async () => {
    const fn = stubFetch(204)
    await expect(adminApi.remove('t', 'u', 'video')).resolves.toBeUndefined()
    expect(fn.mock.calls[0][0]).toBe('/api/admin/units/u/video')
    expect(fn.mock.calls[0][1].method).toBe('DELETE')
  })
})
