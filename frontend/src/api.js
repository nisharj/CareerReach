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
  if (response.ok && binary === 'stream') return response.body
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
  analyzeOnboarding: (revision, online_consent = false) => privateRequest('/onboarding/analyze', json('POST', { revision, online_consent })),
  agyStatus: (signal, usage = false) => privateRequest('/agy/status?usage=' + usage, { signal }),
  agySettings: (signal) => privateRequest('/agy/settings', { signal }),
  saveAgy: (value) => privateRequest('/agy/settings', json('PUT', value)),
  agyTest: () => privateRequest('/agy/test', { method: 'POST' }),
  conversations: (search, signal) => privateRequest('/conversations?q=' + encodeURIComponent(search), { signal }),
  conversation: (id, signal, before = '') => privateRequest('/conversations/' + id + (before ? '?before=' + encodeURIComponent(before) : ''), { signal }),
  createConversation: () => privateRequest('/conversations', json('POST', {})),
  renameConversation: (id, title) => privateRequest('/conversations/' + id, json('PATCH', { title })),
  deleteConversation: (id) => privateRequest('/conversations/' + id, { method: 'DELETE' }),
  sendAssistant: (id, value) => privateRequest('/conversations/' + id + '/messages', json('POST', value)),
  aiHistory: (filters, signal) => privateRequest('/agent/history?' + new URLSearchParams(filters), { signal }),
  aiTask: (id, signal) => privateRequest('/agent/tasks/' + id, { signal }),
  aiStream: (id, signal) => privateRequest('/agent/tasks/' + id + '/stream', { signal }, 'stream'),
  stopTask: (id) => privateRequest('/agent/tasks/' + id + '/cancel', { method: 'POST' }),
  retryTask: (id) => privateRequest('/agent/tasks/' + id + '/retry', { method: 'POST' }),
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
  researchSources: (signal) => privateRequest('/discovery/sources', { signal }),
  registerSource: (value) => privateRequest('/discovery/sources', json('POST', value)),
  startResearch: (value) => privateRequest('/discovery/search', json('POST', value)),
  researchTasks: (signal) => privateRequest('/discovery/tasks', { signal }),
  researchTask: (id, signal) => privateRequest('/discovery/tasks/' + id, { signal }),
  researchStream: (id, signal) => privateRequest('/discovery/tasks/' + id + '/stream', { signal }, 'stream'),
  cancelResearch: (id) => privateRequest('/discovery/tasks/' + id + '/cancel', { method: 'POST' }),
  researchResults: (id, signal) => privateRequest('/discovery/tasks/' + id + '/results', { signal }),
  researchSummary: (signal) => privateRequest('/discovery/summary', { signal }),
  directory: (category, params, signal) => privateRequest('/' + category + '?' + params.toString(), { signal }),
  researchRecord: (category, id, signal) => privateRequest('/' + category + '/' + id, { signal }),
  addResearchRecord: (category, value) => privateRequest('/' + category, json('POST', value)),
  editResearchRecord: (category, id, value) => privateRequest('/' + category + '/' + id, json('PATCH', value)),
  deleteContact: (id) => privateRequest('/contacts/' + id, { method: 'DELETE' }),
  refreshRecord: (category, id) => privateRequest('/' + category + '/' + id + (category === 'jobs' ? '/refresh' : '/research'), { method: 'POST' }),
  requestResearchPlan: (message) => privateRequest('/discovery/plan', json('POST', { message })),
  researchPlan: (id, signal) => privateRequest('/discovery/plan/' + id, { signal }),
}
