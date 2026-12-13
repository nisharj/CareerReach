import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ActionMessage, PageHeading, WorkspaceQuery } from './shared'

export function AiHistory() {
  const [filters, setFilters] = useState({ q: '', status: '', category: '', date: '' })
  const cache = useQueryClient()
  const navigate = useNavigate()
  const history = useQuery({
    queryKey: ['ai-history', filters], queryFn: ({ signal }) => api.aiHistory(filters, signal),
    retry: false, refetchInterval: 3000,
  })
  const retry = useMutation({
    mutationFn: api.retryTask,
    onSuccess: (task) => {
      cache.invalidateQueries({ queryKey: ['ai-history'] })
      navigate('/assistant?conversation=' + task.conversation_id)
    },
  })
  return (
    <>
      <PageHeading title="AI Action History" description="Review assistant tasks, selected context, and sanitized errors." />
      <Card className="workspace-panel workspace-stack">
        <div className="workspace-fields">
          <label>Search tasks<input value={filters.q} onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></label>
          <label>Date (UTC)<input type="date" value={filters.date} onChange={(event) => setFilters({ ...filters, date: event.target.value })} /></label>
          <label>Status<select value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}>
            <option value="">All statuses</option>
            {['pending', 'running', 'completed', 'failed', 'cancelled', 'interrupted'].map((state) => <option key={state}>{state}</option>)}
          </select></label>
          <label>Category<select value={filters.category} onChange={(event) => setFilters({ ...filters, category: event.target.value })}>
            <option value="">All categories</option>
            {['careers', 'profile', 'resume', 'writing', 'roles', 'extraction', 'connection'].map((kind) => <option key={kind}>{kind}</option>)}
          </select></label>
        </div>
        <WorkspaceQuery query={history} name="action history">{({ tasks }) => (
          tasks.length ? <div className="workspace-stack">{tasks.map((task) => (
            <details key={task.id} className="agent-action">
              <summary>{task.category} · {task.status} · {new Date(task.created_at).toLocaleString()}</summary>
              <dl className="agent-status">
                <dt>Task</dt><dd>{task.id}</dd><dt>Model</dt><dd>{task.model}</dd>
                <dt>Started</dt><dd>{task.started_at ? new Date(task.started_at).toLocaleString() : 'Pending'}</dd>
                <dt>Finished</dt><dd>{task.finished_at ? new Date(task.finished_at).toLocaleString() : 'Pending'}</dd>
                <dt>Duration</dt><dd>{task.duration_seconds == null ? 'Pending' : task.duration_seconds + ' s'}</dd>
                <dt>Context</dt><dd>{task.context.join(', ') || 'None'}</dd>
                <dt>Read actions</dt><dd>{task.actions.map((item) => item.tool + ' · ' + item.decision).join(', ') || 'None'}</dd>
                {task.retry_of && <><dt>Retry of</dt><dd>{task.retry_of}</dd></>}
                {task.error && <><dt>Error</dt><dd>{task.error}</dd></>}
              </dl>
              <div className="workspace-actions">
                {task.conversation_id && <Link to={'/assistant?conversation=' + task.conversation_id} className="ui-button">Open conversation</Link>}
                {task.conversation_id && ['failed', 'cancelled', 'interrupted'].includes(task.status) && (
                  <Button onClick={() => retry.mutate(task.id)}>Retry task</Button>
                )}
              </div>
            </details>
          ))}</div> : <p>No AI tasks match these filters.</p>
        )}</WorkspaceQuery>
        <ActionMessage error={retry.error} />
      </Card>
    </>
  )
}

export function AiOverview() {
  const status = useQuery({
    queryKey: ['agy-status', false], queryFn: ({ signal }) => api.agyStatus(signal), retry: false,
    staleTime: 15000, refetchOnWindowFocus: false,
  })
  const history = useQuery({ queryKey: ['ai-history', {}], queryFn: ({ signal }) => api.aiHistory({}, signal), retry: false })
  return (
    <Card className="workspace-panel workspace-stack">
      <h2>AI assistant</h2>
      <p>{status.isSuccess ? `AGY · ${status.data.state} · ${status.data.authenticated ? 'Signed in' : 'Sign-in unverified'}`
        : status.isError ? 'AGY status is unavailable.' : 'Checking AGY…'}</p>
      <p>{status.data?.last_success ? 'Last successful task · ' + new Date(status.data.last_success).toLocaleString() : 'No successful task recorded.'}</p>
      {history.data?.tasks.slice(0, 3).map((task) => <p key={task.id}>{task.category} · {task.status}</p>)}
      <div className="workspace-actions">
        <Link className="ui-button" to="/assistant">Open assistant</Link>
        <Link className="ui-button" to="/resumes">Choose a resume</Link>
        <Link className="ui-button" to="/activity">AI action history</Link>
      </div>
    </Card>
  )
}
