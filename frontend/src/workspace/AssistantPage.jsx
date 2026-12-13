import { useCallback, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { Copy, MessageSquare, Plus, Send, Square } from 'lucide-react'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { agyLabels } from './AgySettings'
import { useTaskStream } from './agentStream'
import { ActionMessage, PageHeading, WorkspaceQuery } from './shared'

const starters = [
  ['Analyze my career profile', 'profile'],
  ['What roles suit my skills?', 'roles'],
  ['Summarize my resume', 'resume'],
  ['Help me prepare a professional introduction', 'writing'],
  ['Which projects should I highlight?', 'profile'],
]
const active = (turn) => ['pending', 'running'].includes(turn?.status)

function formattedLine(line) {
  return line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((piece, index) => {
    if (piece.startsWith('**') && piece.endsWith('**') && piece.length > 4) {
      return <strong key={index}>{piece.slice(2, -2)}</strong>
    }
    if (piece.startsWith('`') && piece.endsWith('`') && piece.length > 2) return <code key={index}>{piece.slice(1, -1)}</code>
    return piece
  })
}

function Markdown({ text }) {
  return <div className="assistant-markdown">{text.split('```').map((part, index) => (
    index % 2 ? <pre key={index}><code>{part.replace(/^[\w+-]*\n/, '')}</code></pre>
      : <div key={index}>{part.split('\n').map((line, lineIndex) => {
        if (/^#{1,6} /.test(line)) return <h3 key={lineIndex}>{formattedLine(line.replace(/^#+ /, ''))}</h3>
        if (/^[-*] /.test(line)) return <p key={lineIndex}>• {formattedLine(line.slice(2))}</p>
        return line ? <p key={lineIndex}>{formattedLine(line)}</p> : null
      })}</div>
  ))}</div>
}

function Turn({ turn, onRetry, onNotice }) {
  const answer = turn.answer || turn.partial
  return (
    <div className="assistant-turn">
      <div className="assistant-user"><strong>You</strong><p>{turn.message}</p></div>
      <div className="assistant-reply">
        <strong>Assistant</strong>
        {answer && <Markdown text={answer} />}
        {active(turn) && <p role="status">{answer ? 'Streaming…' : 'Waiting for AGY…'}</p>}
        {turn.error && <p role="alert" className="inline-error">{turn.error}</p>}
        <div className="workspace-actions">
          {turn.answer && <Button onClick={async () => {
            try {
              await navigator.clipboard.writeText(turn.answer)
              onNotice('Response copied.')
            } catch { onNotice('Clipboard access is unavailable.') }
          }}><Copy size={14} /> Copy response</Button>}
          {!active(turn) && <Button onClick={() => onRetry(turn.id)}>{turn.answer ? 'Regenerate' : 'Retry'}</Button>}
        </div>
      </div>
    </div>
  )
}

function Chat({ conversation, settings, models }) {
  const cache = useQueryClient()
  const [message, setMessage] = useState('')
  const [category, setCategory] = useState('careers')
  const [model, setModel] = useState(settings.model)
  const [context, setContext] = useState(settings.defaults)
  const [started, setStarted] = useState(null)
  const [notice, setNotice] = useState('')
  const [older, setOlder] = useState([])
  const [before, setBefore] = useState(conversation.older_before)
  const [loadedOlder, setLoadedOlder] = useState(false)
  const activeId = started?.id ?? [...conversation.turns].reverse().find(active)?.id
  const resumeList = useQuery({ queryKey: ['resumes'], queryFn: ({ signal }) => api.resumes(signal), retry: false })
  const onFinish = useCallback(() => {
    setStarted(null)
    cache.invalidateQueries({ queryKey: ['conversation', conversation.id] })
    cache.invalidateQueries({ queryKey: ['ai-history'] })
  }, [cache, conversation.id])
  const { snapshot, error: streamError } = useTaskStream(activeId, onFinish)
  const send = useMutation({
    mutationFn: () => api.sendAssistant(conversation.id, { message, category, model, context }),
    onSuccess: (task) => {
      setStarted({ ...task, message })
      setMessage('')
      setNotice('')
      cache.invalidateQueries({ queryKey: ['conversation', conversation.id] })
    },
  })
  const retry = useMutation({
    mutationFn: api.retryTask,
    onSuccess: (task) => {
      setStarted({ ...task, message: conversation.turns.find((turn) => turn.id === task.retry_of)?.message })
      cache.invalidateQueries({ queryKey: ['conversation', conversation.id] })
    },
  })
  const stop = useMutation({ mutationFn: api.stopTask })
  const loadOlder = useMutation({
    mutationFn: () => api.conversation(conversation.id, undefined, loadedOlder ? before : conversation.older_before),
    onSuccess: (result) => {
      setLoadedOlder(true)
      setOlder((list) => [...result.turns, ...list])
      setBefore(result.older_before)
    },
  })
  const turns = [...older, ...conversation.turns.filter((turn) => !older.some((item) => item.id === turn.id))]
  if (started && !turns.some((turn) => turn.id === started.id)) turns.push(started)
  return (
    <Card className="workspace-panel workspace-stack">
      <h2>{conversation.title}</h2>
      {!turns.length && <div className="workspace-stack">
        <p>Start with a career question or choose a prompt to edit.</p>
        <div className="assistant-starters">{starters.map(([label, kind]) => (
          <Button key={label} onClick={() => { setMessage(label); setCategory(kind) }}>{label}</Button>
        ))}</div>
      </div>}
      {(loadedOlder ? before : conversation.older_before) && <div>
        <Button disabled={loadOlder.isPending} onClick={() => loadOlder.mutate()}>Load older messages</Button>
      </div>}
      <div className="assistant-transcript">
        {turns.map((turn) => <Turn key={turn.id} turn={snapshot?.id === turn.id ? snapshot : turn}
          onRetry={(id) => retry.mutate(id)} onNotice={setNotice} />)}
      </div>
      <form className="workspace-stack" onSubmit={(event) => { event.preventDefault(); if (message.trim()) send.mutate() }}>
        <div className="workspace-fields">
          <label>Model<select value={model} onChange={(event) => setModel(event.target.value)}>
            {[...new Set([model, ...models])].map((item) => <option key={item}>{item}</option>)}
          </select></label>
          <label>Resume context<select value={context.resume_id ?? ''} onChange={(event) => setContext({
            ...context, resume_id: event.target.value || null,
          })}>
            <option value="">No resume</option>
            {(resumeList.data?.resumes ?? []).map((resume) => <option key={resume.id} value={resume.id}>{resume.title}</option>)}
          </select></label>
        </div>
        <fieldset className="workspace-actions">
          <legend>Include context</legend>
          {Object.entries({ profile: 'Career profile', projects: 'Projects', history: 'Recent history' }).map(([key, label]) => (
            <label key={key} className="resume-suggestion">
              <input type="checkbox" checked={context[key]} onChange={(event) => setContext({
                ...context, [key]: event.target.checked,
              })} />{label}
            </label>
          ))}
        </fieldset>
        <div className="workspace-fields"><label className="wide-field">Message
          <textarea rows={3} maxLength={8000} value={message} onChange={(event) => setMessage(event.target.value)} />
        </label></div>
        <div className="workspace-actions">
          <Button type="submit" className="workspace-primary" disabled={!settings.consent || !message.trim() || !!activeId || send.isPending}>
            <Send size={15} /> Send message
          </Button>
          {activeId && <Button disabled={stop.isPending} onClick={() => stop.mutate(activeId)}><Square size={15} /> Stop generation</Button>}
        </div>
      </form>
      {!settings.consent && <p>Enable online processing in <Link to="/settings">Settings</Link> before sending a message.</p>}
      <ActionMessage error={send.error || retry.error || stop.error || loadOlder.error || streamError} notice={notice} />
    </Card>
  )
}

export function AssistantPage() {
  const cache = useQueryClient()
  const [params, setParams] = useSearchParams()
  const selected = params.get('conversation')
  const [search, setSearch] = useState('')
  const [title, setTitle] = useState('')
  const [editing, setEditing] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const list = useQuery({ queryKey: ['conversations', search], queryFn: ({ signal }) => api.conversations(search, signal), retry: false })
  const current = useQuery({
    queryKey: ['conversation', selected], queryFn: ({ signal }) => api.conversation(selected, signal),
    enabled: !!selected, retry: false,
  })
  const settings = useQuery({ queryKey: ['agy-settings'], queryFn: ({ signal }) => api.agySettings(signal), retry: false })
  const status = useQuery({ queryKey: ['agy-status', false], queryFn: ({ signal }) => api.agyStatus(signal), retry: false,
    staleTime: 15000, refetchOnWindowFocus: false })
  function select(id) {
    setEditing(false)
    setConfirmDelete(false)
    setParams(id ? { conversation: id } : {})
  }
  const edit = useMutation({
    mutationFn: (action) => action === 'new' ? api.createConversation()
      : action === 'rename' ? api.renameConversation(selected, title) : api.deleteConversation(selected),
    onSuccess: (value, action) => {
      cache.invalidateQueries({ queryKey: ['conversations'] })
      if (action === 'rename') cache.invalidateQueries({ queryKey: ['conversation', selected] })
      select(action === 'delete' ? null : value.id)
    },
  })
  return (
    <>
      <PageHeading title="AI Assistant" description="Career guidance and writing with the context you choose." />
      <p className="assistant-status"><Link to="/discover">Draft and review public research filters in Jobs</Link></p>
      <p className="assistant-status">AGY · {agyLabels[status.data?.state] ?? 'Checking status…'} · <Link to="/settings">Connection settings</Link></p>
      <div className="assistant-layout">
        <Card className="workspace-panel workspace-stack">
          <Button onClick={() => edit.mutate('new')} disabled={edit.isPending}><Plus size={16} /> New conversation</Button>
          <label className="assistant-input">Search conversations<input value={search} onChange={(event) => setSearch(event.target.value)} /></label>
          <WorkspaceQuery query={list} name="conversations">{({ conversations }) => (
            <ul className="resume-list">{conversations.map((item) => <li key={item.id}>
              <Button className="resume-row" aria-pressed={selected === item.id} onClick={() => select(item.id)}>
                <MessageSquare size={15} />{item.title}
              </Button>
            </li>)}</ul>
          )}</WorkspaceQuery>
          {current.data && <div className="workspace-stack">
            {editing ? <form onSubmit={(event) => { event.preventDefault(); edit.mutate('rename') }} className="workspace-stack">
              <label className="assistant-input">Conversation title<input required maxLength={100} value={title}
                onChange={(event) => setTitle(event.target.value)} /></label>
              <Button type="submit">Save title</Button>
            </form> : <Button onClick={() => { setTitle(current.data.title); setEditing(true) }}>Rename conversation</Button>}
            <Button onClick={() => setConfirmDelete(true)}>Delete conversation</Button>
            {confirmDelete && <div className="workspace-confirm"><p>Delete this conversation and its messages?</p>
              <Button onClick={() => edit.mutate('delete')}>Confirm deletion</Button>
              <Button onClick={() => setConfirmDelete(false)}>Keep conversation</Button>
            </div>}
          </div>}
          <ActionMessage error={edit.error} />
        </Card>
        {selected ? <WorkspaceQuery query={current} name="conversation">{(conversation) => (
          <WorkspaceQuery query={settings} name="context settings">{(config) => (
            <Chat key={conversation.id} conversation={conversation} settings={config} models={status.data?.models ?? []} />
          )}</WorkspaceQuery>
        )}</WorkspaceQuery> : <Card className="empty-card">
          <MessageSquare size={24} /><h2>Start a conversation</h2>
          <p>Ask about your skills, resume, career options, or professional writing.</p>
          <Button onClick={() => edit.mutate('new')}>Create a conversation</Button>
        </Card>}
      </div>
    </>
  )
}
