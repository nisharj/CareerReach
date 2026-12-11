let pendingSession
let session

class ApiError extends Error {
  constructor(status) {
    super('CareerReach could not load this information.')
    this.status = status
  }
}

async function request(path, options = {}) {
  const response = await fetch('/api/v1' + path, {
    ...options,
    credentials: 'omit',
    headers: { Accept: 'application/json', ...options.headers },
  })
  if (!response.ok) throw new ApiError(response.status)
  const payload = await response.json()
  if (!payload.data || payload.error) throw new ApiError(response.status)
  return payload.data
}

function ensureSession() {
  pendingSession ??= request('/session', {
    method: 'POST',
    headers: { 'X-CareerReach-Client': 'dashboard' },
  }).then((credentials) => {
    session = credentials
    return credentials
  }).finally(() => { pendingSession = undefined })
  return pendingSession
}

export const api = {
  health: (signal) => request('/health', { signal }),
  readiness: (signal) => request('/ready', { signal }),
  async system(signal) {
    const credentials = session ?? await ensureSession()
    const readSystem = (token) => request('/system', {
      signal,
      headers: { 'X-CareerReach-Session': token },
    })
    try {
      return await readSystem(credentials.session_token)
    } catch (error) {
      if (error.status !== 401) throw error
      const renewed = session !== credentials ? session : await ensureSession()
      return readSystem(renewed.session_token)
    }
  },
}
