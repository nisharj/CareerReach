const storageKey = 'careerreach-session'
let pendingSession
let session
let launchGrant

if (typeof window !== 'undefined') {
  try {
    session = JSON.parse(sessionStorage.getItem(storageKey))
  } catch {
    session = undefined
  }
  const match = window.location.hash.match(/^#launch=([a-f0-9]{64})$/)
  if (match) {
    launchGrant = match[1]
    session = undefined
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search)
  }
}

export class ApiError extends Error {
  constructor(status, code, message = 'CareerReach could not load this information.') {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request(path, options = {}, binary = false) {
  const response = await fetch('/api/v1' + path, {
    ...options,
    credentials: 'omit',
    headers: { Accept: binary ? 'application/octet-stream' : 'application/json', ...options.headers },
  })
  if (response.ok && binary) return response.blob()
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload?.data || payload.error) {
    throw new ApiError(response.status, payload?.error?.code, payload?.error?.message)
  }
  return payload.data
}

function ensureSession() {
  if (!launchGrant) throw new ApiError(401, 'launch_required', 'Open CareerReach from the launcher to unlock it.')
  pendingSession ??= request('/session', {
    method: 'POST',
    headers: { 'X-CareerReach-Client': 'dashboard', 'X-CareerReach-Launch': launchGrant },
  }).then((credentials) => {
    session = credentials
    launchGrant = undefined
    try { sessionStorage.setItem(storageKey, JSON.stringify(credentials)) } catch { /* Browser storage is optional. */ }
    return credentials
  }).finally(() => { pendingSession = undefined })
  return pendingSession
}

async function privateRequest(path, options = {}, binary = false) {
  const credentials = session ?? await ensureSession()
  try {
    return await request(path, {
      ...options,
      headers: {
        ...options.headers,
        'X-CareerReach-Session': credentials.session_token,
        'X-CareerReach-CSRF': credentials.csrf_token,
      },
    }, binary)
  } catch (error) {
    if (error.status !== 401) throw error
    session = undefined
    try { sessionStorage.removeItem(storageKey) } catch { /* Browser storage is optional. */ }
    throw new ApiError(401, 'launch_required', 'Your session ended. Open CareerReach from the launcher.')
  }
}

function json(method, body) {
  return { method, body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }
}

export const api = {
  health: (signal) => request('/health', { signal }),
  readiness: (signal) => request('/ready', { signal }),
  system: (signal) => privateRequest('/system', { signal }),
  profile: (signal) => privateRequest('/profile', { signal }),
  onboarding: (signal) => privateRequest('/onboarding', { signal }),
  startOnboarding: (resume_id) => privateRequest('/onboarding/start', json('POST', { resume_id })),
  analyzeOnboarding: (revision) => privateRequest('/onboarding/analyze', json('POST', { revision })),
  saveOnboarding: (revision, stage, profile) => privateRequest('/onboarding', json('PUT', { revision, stage, profile })),
  confirmOnboarding: (revision, profile) => privateRequest('/onboarding/confirm', json('POST', { revision, profile, confirmed: true })),
  saveProfile: (profile, revision) => privateRequest('/profile', json('PUT', { profile, revision })),
  deleteProfile: (revision) => privateRequest('/profile', json('DELETE', { revision })),
  resumes: (signal) => privateRequest('/resumes', { signal }),
  resume: (id, signal) => privateRequest('/resumes/' + id, { signal }),
  upload: (file, signal) => privateRequest('/resumes', {
    method: 'POST', body: file, signal,
    headers: { 'Content-Type': 'application/octet-stream', 'X-CareerReach-Filename': encodeURIComponent(file.name) },
  }),
  updateResume: (id, payload) => privateRequest('/resumes/' + id, json('PATCH', payload)),
  defaultResume: (id) => privateRequest('/resumes/' + id + '/default', { method: 'PUT' }),
  deleteResume: (id) => privateRequest('/resumes/' + id, { method: 'DELETE' }),
  downloadResume: (id) => privateRequest('/resumes/' + id + '/download', {}, true),
  approve: (id, selected, revision) => privateRequest('/resumes/' + id + '/approve', json('POST', { selected, revision })),
}
