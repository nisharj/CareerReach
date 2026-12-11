import { expect, it, vi } from 'vitest'

it('propagates failed readiness and forwards a request cancellation signal', async () => {
  const signal = new AbortController().signal
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 503 }))
  vi.stubGlobal('fetch', fetch)
  try {
    const { api } = await import('./api')
    await expect(api.readiness(signal)).rejects.toMatchObject({ status: 503 })
    expect(fetch).toHaveBeenCalledWith('/api/v1/ready', expect.objectContaining({ signal }))
  } finally {
    vi.unstubAllGlobals()
  }
})

it('bootstraps a session, renews it once after a restart and sends tokens only to the local API', async () => {
  const response = (data, status = 200) => new Response(JSON.stringify({ data, error: null }), { status })
  const fetch = vi.fn()
    .mockResolvedValueOnce(response({ session_token: 'first', csrf_token: 'csrf' }))
    .mockResolvedValueOnce(response({ version: '0.1.0' }))
    .mockResolvedValueOnce(response(null, 401))
    .mockResolvedValueOnce(response({ session_token: 'second', csrf_token: 'new-csrf' }))
    .mockResolvedValueOnce(response({ version: '0.1.0' }))
  vi.stubGlobal('fetch', fetch)
  try {
    const { api } = await import('./api')
    const signal = new AbortController().signal
    expect(await api.system(signal)).toEqual({ version: '0.1.0' })
    expect(await api.system(signal)).toEqual({ version: '0.1.0' })
    expect(fetch).toHaveBeenCalledTimes(5)
    expect(fetch).toHaveBeenNthCalledWith(1, '/api/v1/session', expect.objectContaining({
      method: 'POST',
      credentials: 'omit',
      headers: expect.objectContaining({ 'X-CareerReach-Client': 'dashboard' }),
    }))
    expect(fetch).toHaveBeenNthCalledWith(5, '/api/v1/system', expect.objectContaining({
      signal,
      headers: expect.objectContaining({ 'X-CareerReach-Session': 'second' }),
    }))
  } finally {
    vi.unstubAllGlobals()
  }
})
