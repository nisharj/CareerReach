import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ActionMessage, WorkspaceQuery } from './shared'

export const agyLabels = {
  unavailable: 'Unavailable', authenticated: 'Authenticated · verification needed', ready: 'Ready for inference',
  authentication: 'Authentication required', incompatible: 'Incompatible version', quota: 'Quota exhausted',
  unknown: 'Unknown',
}

function Config({ initial, status }) {
  const [draft, setDraft] = useState(initial)
  const [task, setTask] = useState(null)
  const cache = useQueryClient()
  const check = useQuery({
    queryKey: ['ai-task', task], queryFn: ({ signal }) => api.aiTask(task, signal),
    enabled: !!task, refetchInterval: (query) => ['pending', 'running', undefined].includes(query.state.data?.status) ? 500 : false,
  })
  const save = useMutation({
    mutationFn: () => api.saveAgy(draft),
    onSuccess: (value) => cache.setQueryData(['agy-settings'], value),
  })
  const test = useMutation({ mutationFn: api.agyTest, onSuccess: (value) => setTask(value.id) })
  const running = task && (!check.data || ['pending', 'running'].includes(check.data.status))
  const options = [...new Set([draft.model, ...(status?.models ?? [])])]
  return (
    <form className="workspace-stack" onSubmit={(event) => { event.preventDefault(); save.mutate() }}>
      <fieldset className="workspace-stack" disabled={save.isPending}>
        <label className="resume-suggestion">
          <input type="checkbox" checked={draft.consent}
            onChange={(event) => setDraft({ ...draft, consent: event.target.checked })} />
          I allow AGY to process my assistant messages and the context I select online.
        </label>
        <p>Changing this permission and saving revokes access for future messages and stops active requests.</p>
        <div className="workspace-fields">
          <label>Default model<select value={draft.model} onChange={(event) => setDraft({ ...draft, model: event.target.value })}>
            {options.map((model) => <option key={model}>{model}</option>)}
          </select></label>
          <label>Task timeout (seconds)<input type="number" min={10} max={120} required value={draft.timeout}
            onChange={(event) => setDraft({ ...draft, timeout: Number(event.target.value) })} /></label>
          <label>Concurrent tasks<input type="number" min={1} max={2} required value={draft.concurrency}
            onChange={(event) => setDraft({ ...draft, concurrency: Number(event.target.value) })} /></label>
        </div>
        <fieldset className="workspace-actions">
          <legend>Default context</legend>
          {Object.entries({ profile: 'Career profile', projects: 'Projects', history: 'Conversation history' }).map(([key, label]) => (
            <label key={key} className="resume-suggestion">
              <input type="checkbox" checked={draft.defaults[key]} onChange={(event) => setDraft({
                ...draft, defaults: { ...draft.defaults, [key]: event.target.checked },
              })} />{label}
            </label>
          ))}
        </fieldset>
        <div className="workspace-actions">
          <Button type="submit" className="workspace-primary">Save AGY settings</Button>
          <Button disabled={test.isPending || !!running || !!check.error}
            onClick={() => test.mutate()}>Run guarded inference test</Button>
          {running && <Button onClick={() => api.stopTask(task).catch(() => check.refetch())}>Stop test</Button>}
        </div>
      </fieldset>
      <ActionMessage error={save.error || test.error || check.error} notice={save.isSuccess ? 'Settings saved.' : ''} />
      {task && <p role="status">{running ? 'Testing with synthetic data…' : check.data?.error ||
        (check.data?.status === 'completed' ? 'Guarded inference test passed. Refresh status to see readiness.' : '')}</p>}
    </form>
  )
}

export function AgySettings() {
  const [includeUsage, setIncludeUsage] = useState(false)
  const status = useQuery({
    queryKey: ['agy-status', includeUsage], queryFn: ({ signal }) => api.agyStatus(signal, includeUsage), retry: false,
    refetchOnWindowFocus: false,
  })
  const config = useQuery({ queryKey: ['agy-settings'], queryFn: ({ signal }) => api.agySettings(signal), retry: false })
  return (
    <Card className="workspace-panel workspace-stack">
      <h2>Antigravity (AGY)</h2>
      <div className="workspace-actions">
        <Button disabled={status.isFetching} onClick={() => status.refetch()}>Detect or refresh AGY</Button>
        <Button disabled={status.isFetching} onClick={() => includeUsage ? status.refetch() : setIncludeUsage(true)}>Check usage</Button>
      </div>
      <WorkspaceQuery query={status} name="AGY status">{(info) => (
        <>
          <dl className="agent-status">
            <dt>Status</dt><dd>{agyLabels[info.state] ?? 'Unknown'}</dd>
            <dt>Executable</dt><dd>{info.path ?? 'Undetected'}</dd>
            <dt>Version</dt><dd>{info.version ?? 'Unknown'}</dd>
            <dt>Authentication</dt><dd>{info.authenticated == null ? 'Unknown' : info.authenticated ? 'Signed in' : 'Sign-in required'}</dd>
            <dt>Last successful task</dt><dd>{info.last_success ? new Date(info.last_success).toLocaleString() : 'None recorded'}</dd>
            <dt>Last connection error</dt><dd>{info.error_message ?? 'None reported'}</dd>
          </dl>
          {includeUsage && <p>{info.usage.length
            ? info.usage.map((item) => Math.round(item.remaining_fraction * 100) + '% remaining').join(' · ')
            : 'Usage information is unavailable.'}</p>}
        </>
      )}</WorkspaceQuery>
      <WorkspaceQuery query={config} name="AGY settings">{(value) => <Config initial={value} status={status.data} />}</WorkspaceQuery>
    </Card>
  )
}
