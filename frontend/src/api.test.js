import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const grant = 'a'.repeat(64)

function response(data, status = 200) {
  return new Response(JSON.stringify({ data, error: null }), { status })
}

beforeEach(() => vi.resetModules())
afterEach(() => vi.unstubAllGlobals())

it('propagates failed readiness and preserves request cancellation', async () => {
  const signal = new AbortController().signal
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 503 }))
  vi.stubGlobal('fetch', fetch)
  const { api } = await import('./api')
  await expect(api.readiness(signal)).rejects.toMatchObject({ status: 503 })
  expect(fetch).toHaveBeenCalledWith('/api/v1/ready', expect.objectContaining({ signal }))
})

it('exchanges the launcher grant, protects writes, and clears the expired session', async () => {
  const storage = { getItem: vi.fn(), setItem: vi.fn(), removeItem: vi.fn() }
  const replaceState = vi.fn()
  vi.stubGlobal('window', { location: { hash: '#launch=' + grant, pathname: '/', search: '' },
    history: { state: null, replaceState } })
  vi.stubGlobal('sessionStorage', storage)
  const fetch = vi.fn()
    .mockResolvedValueOnce(response({ session_token: 'session', csrf_token: 'csrf' }))
    .mockResolvedValueOnce(response({ revision: 'saved' }))
    .mockResolvedValueOnce(response(null, 401))
  vi.stubGlobal('fetch', fetch)
  const { api } = await import('./api')
  expect(await api.saveProfile({ name: 'Synthetic' }, null)).toEqual({ revision: 'saved' })
  await expect(api.profile()).rejects.toMatchObject({ code: 'launch_required' })
  await expect(api.profile()).rejects.toMatchObject({ code: 'launch_required' })
  expect(fetch).toHaveBeenCalledTimes(3)
  expect(replaceState).toHaveBeenCalledWith(null, '', '/')
  expect(storage.removeItem).toHaveBeenCalled()
  expect(fetch).toHaveBeenNthCalledWith(1, '/api/v1/session', expect.objectContaining({
    method: 'POST',
    credentials: 'omit',
    headers: expect.objectContaining({ 'X-CareerReach-Launch': grant }),
  }))
  expect(fetch).toHaveBeenNthCalledWith(2, '/api/v1/profile', expect.objectContaining({
    method: 'PUT',
    body: JSON.stringify({ profile: { name: 'Synthetic' }, revision: null }),
    headers: expect.objectContaining({ 'X-CareerReach-Session': 'session', 'X-CareerReach-CSRF': 'csrf' }),
  }))
})
