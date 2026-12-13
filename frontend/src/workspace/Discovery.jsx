import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { Bookmark, ExternalLink, Filter, Search, X } from 'lucide-react'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { consumeTaskStream } from './agentStream'
import { ActionMessage, PageHeading, WorkspaceQuery } from './shared'

const pages = {
  jobs: ['Jobs', 'Search published openings from registered company boards.'],
  companies: ['Companies', 'Keep a research directory of companies, public sources, and notes.'],
  startups: ['Startups', 'Explore registered startups and their published hiring activity.'],
  contacts: ['Hiring Contacts', 'Find publicly published professional recruitment channels.'],
  opportunities: ['Hidden Opportunities', 'Distinguish confirmed vacancies from public hiring signals and potential leads.'],
}
const paths = { jobs: '/discover', companies: '/companies', startups: '/startups', contacts: '/contacts', opportunities: '/opportunities' }
const active = (task) => ['pending', 'running'].includes(task?.status)
const readable = (text) => text?.replaceAll('_', ' ') ?? ''
const dateOnly = (value) => value?.slice(0, 10) ?? 'Unknown'
const recordName = (item) => item.title ?? item.name
const detailsKind = (kind) => kind === 'startups' ? 'companies' : kind
const omitted = new Set(['id', 'kind', 'company_id', 'title', 'name', 'saved', 'irrelevant', 'notes', 'tags', 'verification',
  'confidence', 'verification_reason', 'discovered_at', 'checked_at', 'user_fields', 'company_name'])
const generalFields = { keywords: 'Keywords', company: 'Company', location: 'Location', industry: 'Industry' }
const extraFields = {
  jobs: { title: 'Job title', skills: 'Skills (comma separated)', experience: 'Experience', employment: 'Employment type' },
  startups: { stage: 'Stage', size: 'Company size', skills: 'Technology (comma separated)' },
  companies: { stage: 'Stage', size: 'Company size', skills: 'Technology (comma separated)' },
}

export function filtersFrom(input) {
  const options = {}
  for (const [key, value] of Object.entries(input)) {
    if (value === '' || value == null) continue
    if (key === 'skills') options[key] = Array.isArray(value) ? value : value.split(',').map((word) => word.trim()).filter(Boolean)
    else if (['hiring', 'fresher'].includes(key)) options[key] = value === true || value === 'true'
    else options[key] = value
  }
  return options
}

export function queryParams(values) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    for (const entry of Array.isArray(value) ? value : [value]) params.append(key, entry)
  }
  return params
}

function Field({ label, ...props }) {
  return <label><span>{label}</span><input {...props} /></label>
}

function LinkOut({ url, children }) {
  return /^https?:\/\//i.test(url ?? '') ? <a className="discovery-link" href={url} rel="noopener noreferrer" target="_blank">
    {children} <ExternalLink aria-hidden="true" size={13} />
  </a> : null
}

function FiltersPanel({ category, values, change }) {
  const set = (key, value) => change({ ...values, [key]: value })
  return (
    <div className="workspace-stack">
      <div className="workspace-fields">
        {Object.entries(generalFields).map(([key, label]) => (
          <Field key={key} label={label} maxLength={200} value={values[key] ?? ''} onChange={(event) => set(key, event.target.value)} />
        ))}
      </div>
      <details>
        <summary><Filter size={14} /> More filters</summary>
        <div className="workspace-fields discovery-filters">
          {Object.entries(extraFields[category] ?? {}).map(([key, label]) => (
            <Field key={key} label={label} value={values[key] ?? ''} onChange={(event) => set(key, event.target.value)} />
          ))}
          {['jobs', 'startups', 'companies'].includes(category) && <>
            <label>Work arrangement<select value={values.arrangement ?? ''} onChange={(event) => set('arrangement', event.target.value)}>
              <option value="">Any arrangement</option><option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option><option value="on_site">On-site</option>
            </select></label>
            <label>Fresher eligibility<select value={values.fresher ?? ''} onChange={(event) => set('fresher', event.target.value)}>
              <option value="">Any or unknown</option><option value="true">Explicitly eligible</option>
              <option value="false">Explicitly ineligible</option>
            </select></label>
          </>}
          {category === 'jobs' && <Field label="Posted on or after" type="date" value={values.published_after ?? ''}
            onChange={(event) => set('published_after', event.target.value)} />}
          {['companies', 'startups'].includes(category) && <label>Hiring activity<select value={values.hiring ?? ''}
            onChange={(event) => set('hiring', event.target.value)}>
            <option value="">Any hiring status</option><option value="true">Confirmed vacancies</option>
          </select></label>}
        </div>
      </details>
    </div>
  )
}

function ResearchProgress({ id, finished, sources }) {
  const cache = useQueryClient()
  const [warning, setWarning] = useState(null)
  const task = useQuery({
    queryKey: ['research-task', id], queryFn: ({ signal }) => api.researchTask(id, signal),
    retry: false, refetchInterval: (item) => !item.state.data || active(item.state.data) ? 2000 : false,
  })
  const stop = useMutation({ mutationFn: () => api.cancelResearch(id) })
  const shouldStream = !task.data || active(task.data)
  useEffect(() => {
    if (!shouldStream) return
    const controller = new AbortController()
    const listen = async () => {
      try {
        await consumeTaskStream(await api.researchStream(id, controller.signal), (snapshot) => {
          cache.setQueryData(['research-task', id], snapshot)
        })
      } catch {
        if (!controller.signal.aborted) setWarning('Live updates disconnected. Status is refreshing periodically.')
      }
    }
    listen()
    return () => controller.abort()
  }, [cache, id, shouldStream])
  useEffect(() => {
    if (task.data && !active(task.data)) {
      cache.invalidateQueries({ queryKey: ['directory'] })
      cache.invalidateQueries({ queryKey: ['research-summary'] })
    }
  }, [cache, task.data?.status])
  return <Card className="workspace-panel workspace-stack">
    <WorkspaceQuery query={task} name="research task">{(value) => (
      <>
        <div className="discovery-heading">
          <h2>Research progress</h2>
          {active(value) ? <Button disabled={stop.isPending || stop.isSuccess} onClick={() => stop.mutate()}>
            <X size={15} /> Cancel research
          </Button> : <Button onClick={finished}>Dismiss</Button>}
        </div>
        <p role="status">{value.status === 'partial' ? 'Partially completed' : readable(value.status)} · {value.processed} of {value.parameters.source_ids.length} sources checked · {value.results.length} results · {value.results_saved} saved</p>
        {active(value) && sources[value.parameters.source_ids[value.processed]] && (
          <p>Checking {sources[value.parameters.source_ids[value.processed]]}</p>
        )}
        {warning && active(value) && <p>{warning}</p>}
        {value.errors.map((item, index) => <p className="inline-error" key={index}>
          {sources[item.source_id] ? sources[item.source_id] + ' · ' : ''}{item.message}
        </p>)}
        {!active(value) && value.results.length > 0 && <p>Open the research results below to inspect the records from this task.</p>}
        {value.status === 'completed' && !value.results.length && <p>No results matched the selected filters.</p>}
        <ActionMessage error={stop.error} />
      </>
    )}</WorkspaceQuery>
  </Card>
}

function PlanPanel({ apply }) {
  const [message, setMessage] = useState('')
  const [id, setId] = useState(null)
  const start = useMutation({ mutationFn: () => api.requestResearchPlan(message), onSuccess: (task) => setId(task.id) })
  const plan = useQuery({
    queryKey: ['research-plan', id], queryFn: ({ signal }) => api.researchPlan(id, signal), enabled: !!id,
    retry: false, refetchInterval: (item) => !item.state.data || active(item.state.data) ? 600 : false,
  })
  return <details className="discovery-plan">
    <summary>Draft filters with AGY</summary>
    <div className="workspace-stack">
      <p>This sends only your search phrase to AGY when online processing is enabled. Review the suggested filters before starting research.</p>
      <Field label="Search phrase for AGY" maxLength={600} value={message} onChange={(event) => setMessage(event.target.value)} />
      <div><Button disabled={!message.trim() || start.isPending} onClick={() => start.mutate()}>Suggest filters</Button></div>
      <ActionMessage error={start.error || plan.error} />
      {plan.data?.plan && <div className="workspace-stack">
        <p>{Object.entries(plan.data.plan).filter(([, value]) => value && (!Array.isArray(value) || value.length))
          .map(([key, value]) => readable(key) + ' · ' + String(value)).join('  /  ')}</p>
        <div><Button onClick={() => apply(plan.data.plan)}>Use suggested filters</Button></div>
      </div>}
      {!!id && active(plan.data) && <p role="status">Preparing filter suggestions…</p>}
      {plan.data?.status === 'failed' && <p role="alert">AGY could not prepare filters ({readable(plan.data.error)}). Structured search remains available.</p>}
    </div>
  </details>
}

function RecordForm({ category, companies, existing, done }) {
  const cache = useQueryClient()
  const [values, setValues] = useState(() => existing ? { ...existing, technologies: existing.technologies?.join(', ') } : {})
  const [startup, setStartup] = useState(!!existing?.startup)
  const [completeError, setCompleteError] = useState(null)
  const fields = category === 'companies'
    ? { name: 'Company name', website: 'Official website', industry: 'Industry', location: 'Locations',
      description: 'Description', founded: 'Founding year', size: 'Company size', stage: 'Stage', funding: 'Published funding',
      careers: 'Careers page', technologies: 'Public technologies (comma separated)' }
    : { name: 'Contact or team name', designation: 'Designation', department: 'Department', email: 'Professional email',
      profile_url: 'Public professional profile', channel: 'Published recruitment channel' }
  const commit = useMutation({
    mutationFn: () => {
      const payload = Object.fromEntries(Object.keys(fields).map((key) => [key, values[key] || '']))
      for (const key of ['email', 'careers', 'profile_url', 'channel']) if (key in payload && !payload[key]) payload[key] = null
      if (category === 'companies') {
        payload.startup = startup
        payload.technologies = payload.technologies.split(',').map((value) => value.trim()).filter(Boolean)
      }
      return existing
        ? api.editResearchRecord(category, existing.id, { [category === 'companies' ? 'company' : 'contact']: payload })
        : api.addResearchRecord(category, category === 'contacts' ? { ...payload, company_id: values.company_id } : payload)
    },
    onSuccess: (record) => {
      cache.invalidateQueries({ queryKey: ['directory'] })
      cache.invalidateQueries({ queryKey: ['research-record'] })
      cache.invalidateQueries({ queryKey: ['research-summary'] })
      setCompleteError(null)
      done(record)
    },
  })
  return <form className="workspace-stack" onSubmit={(event) => {
    event.preventDefault()
    if (category === 'contacts' && !existing && !values.company_id) {
      setCompleteError(new Error('Choose a registered company.'))
      return
    }
    commit.mutate()
  }}>
    {category === 'contacts' && !existing && <label>Company<select required value={values.company_id ?? ''}
      onChange={(event) => setValues({ ...values, company_id: event.target.value })}>
      <option value="">Choose a company</option>{companies.map((company) => <option key={company.id} value={company.id}>{company.name}</option>)}
    </select></label>}
    <div className="workspace-fields">
      {Object.entries(fields).map(([key, label]) => <Field key={key} label={label}
        required={['name', 'website'].includes(key)} type={key === 'email' ? 'email' : ['website', 'careers', 'channel', 'profile_url'].includes(key) ? 'url' : 'text'}
        value={values[key] ?? ''} onChange={(event) => setValues({ ...values, [key]: event.target.value })} />)}
    </div>
    {category === 'companies' && <label><input type="checkbox" checked={startup} onChange={(event) => setStartup(event.target.checked)} /> Identify as startup</label>}
    {category === 'contacts' && <p>Enter only a published professional address or recruiting channel you have permission to save.</p>}
    <div><Button type="submit" className="workspace-primary" disabled={commit.isPending}>{existing ? 'Save corrections' : category === 'companies' ? 'Add company' : 'Add contact'}</Button></div>
    <ActionMessage error={commit.error || completeError} />
  </form>
}

function SourceForm({ company, sources, saved }) {
  const [form, setForm] = useState({ kind: 'greenhouse', title: '', board: '', url: '' })
  const save = useMutation({
    mutationFn: () => api.registerSource({ ...form, company_id: company.id, board: form.board || null, url: form.url || null }),
    onSuccess: (value) => { setForm({ ...form, board: '', url: '', title: '' }); saved(value) },
  })
  const board = ['greenhouse', 'lever', 'ashby'].includes(form.kind)
  return <form className="workspace-stack" onSubmit={(event) => { event.preventDefault(); save.mutate() }}>
    <p>Register a documented public job board or a page that permits automated access. CareerReach checks robots rules for pages and feeds.</p>
    <div className="workspace-fields">
      <label>Source type<select value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value, board: '', url: '' })}>
        {sources.adapters.map((item) => <option key={item.kind} value={item.kind}>{item.name}</option>)}
      </select></label>
      <Field label="Source title" required maxLength={200} value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
      {board ? <Field label="Board identifier" required value={form.board} onChange={(event) => setForm({ ...form, board: event.target.value })} />
        : <Field label="Public page URL" type="url" required value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} />}
    </div>
    <div><Button type="submit" disabled={save.isPending}>Register source</Button></div>
    <ActionMessage error={save.error} />
  </form>
}

function RecordDetail({ category, id, sources, startTask, close }) {
  const kind = detailsKind(category)
  const cache = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [notes, setNotes] = useState(null)
  const [tags, setTags] = useState(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [notice, setNotice] = useState('')
  const result = useQuery({ queryKey: ['research-record', kind, id], queryFn: ({ signal }) => api.researchRecord(kind, id, signal), retry: false })
  const mutation = useMutation({
    mutationFn: ({ action, changes }) => action === 'refresh' ? api.refreshRecord(kind, id)
      : action === 'delete' ? api.deleteContact(id) : api.editResearchRecord(kind, id, changes),
    onSuccess: (value, { action }) => {
      if (action === 'refresh') startTask(value)
      else {
        cache.invalidateQueries({ queryKey: ['directory'] })
        cache.invalidateQueries({ queryKey: ['research-record'] })
        cache.invalidateQueries({ queryKey: ['research-summary'] })
        cache.invalidateQueries({ queryKey: ['research-task'] })
        if (action === 'delete') close()
        else setNotice('Record updated.')
      }
    },
  })
  return <Card className="workspace-panel workspace-stack discovery-detail">
    <WorkspaceQuery query={result} name="record">{(detail) => {
      const item = detail.record
      return <>
        <div className="discovery-heading"><h2>{recordName(item)}</h2><Button onClick={close}>Close details</Button></div>
        <p>{readable(item.verification)} · {item.confidence} confidence. {item.verification_reason}</p>
        {item.user_fields.length > 0 && <p>User-provided fields · {item.user_fields.map(readable).join(', ')}</p>}
        {detail.company && <p>Company · <Link to={'/companies?record=' + detail.company.id}>{detail.company.name}</Link></p>}
        <p>Discovered {dateOnly(item.discovered_at)} · Last checked {dateOnly(item.checked_at)}</p>
        <dl className="agent-status">
          {Object.entries(item).filter(([key, value]) => !omitted.has(key) && value != null && value !== '' && !(Array.isArray(value) && !value.length))
            .map(([key, value]) => <div className="discovery-fact" key={key}><dt>{readable(key)}</dt>
              <dd>{typeof value === 'string' && /^https?:\/\//.test(value)
                ? <LinkOut url={value}>{key === 'application_url' ? 'Open original listing' : value}</LinkOut> : Array.isArray(value)
                  ? value.join(', ') : typeof value === 'boolean' ? value ? 'Yes' : 'No'
                    : value}</dd></div>)}
        </dl>
        {kind === 'contacts' && <p>Publication does not establish mailbox deliverability.</p>}
        <div className="workspace-actions">
          <Button disabled={mutation.isPending} onClick={() => mutation.mutate({ action: 'edit', changes: { saved: !item.saved } })}>
            <Bookmark size={15} /> {item.saved ? 'Remove from saved' : 'Save record'}
          </Button>
          {kind === 'jobs' && <Button onClick={() => mutation.mutate({ action: 'edit', changes: { irrelevant: !item.irrelevant } })}>
            {item.irrelevant ? 'Mark relevant' : 'Mark irrelevant'}
          </Button>}
          {['jobs', 'companies'].includes(kind) && <Button onClick={() => mutation.mutate({ action: 'refresh' })}>
            {kind === 'companies' ? 'Research company' : 'Refresh listing'}
          </Button>}
          {['companies', 'contacts'].includes(kind) && <Button onClick={() => setEditing(!editing)}>{editing ? 'Close editor' : 'Edit record'}</Button>}
          {item.email && <Button onClick={async () => {
            try { await navigator.clipboard.writeText(item.email); setNotice('Email copied.') }
            catch { setNotice('Clipboard is unavailable.') }
          }}>Copy email</Button>}
          {kind === 'contacts' && <Button onClick={() => setConfirmDelete(!confirmDelete)}>Delete contact</Button>}
          {confirmDelete && <Button onClick={() => mutation.mutate({ action: 'delete' })}>Confirm contact deletion</Button>}
        </div>
        {editing && <RecordForm category={kind} existing={item} companies={[]} done={() => setEditing(false)} />}
        <form className="workspace-stack" onSubmit={(event) => {
          event.preventDefault()
          mutation.mutate({ action: 'edit', changes: {
            notes: notes ?? item.notes, tags: (tags ?? item.tags.join(', ')).split(',').map((tag) => tag.trim()).filter(Boolean),
          } })
        }}>
          <div className="workspace-fields">
            <label>Private notes<textarea rows={2} maxLength={4000} value={notes ?? item.notes} onChange={(event) => setNotes(event.target.value)} /></label>
            <Field label="Tags (comma separated)" value={tags ?? item.tags.join(', ')} onChange={(event) => setTags(event.target.value)} />
          </div>
          <div><Button type="submit">Save notes and tags</Button></div>
        </form>
        <ActionMessage error={mutation.error} notice={notice} />
        {kind === 'companies' && <>
          <h3>Company sources</h3>
          {detail.sources.length ? <ul>{detail.sources.map((source) => <li key={source.id}>
            <LinkOut url={source.url}>{source.title}</LinkOut> · Last fetched {dateOnly(source.last_fetched_at)}
          </li>)}</ul> : <p>No sources are registered.</p>}
          {sources && <details><summary>Register a source</summary><SourceForm company={item} sources={sources} saved={() => {
            cache.invalidateQueries({ queryKey: ['research-record', kind, id] })
            cache.invalidateQueries({ queryKey: ['research-sources'] })
          }} /></details>}
          <h3>Jobs, recruitment contacts and hiring signals</h3>
          {detail.related.length ? <ul>{detail.related.map((row) => <li key={row.id}>
            <Link to={paths[row.kind] + '?record=' + row.id}>{recordName(row)}</Link> · {readable(row.kind)}
          </li>)}</ul> : <p>No related records have been found.</p>}
        </>}
        <h3>Source evidence</h3>
        {detail.evidence.length ? <div className="workspace-stack">
          {detail.evidence.map((entry) => <details key={entry.id} className="agent-action">
            <summary>{readable(entry.field)} · {entry.source_title}</summary>
            <p>{entry.excerpt}</p>
            <p>{entry.value}</p>
            <p>Retrieved {dateOnly(entry.retrieved_at)} · {readable(entry.extraction_method)}</p>
            <LinkOut url={entry.source_url}>Open evidence source</LinkOut>
          </details>)}
        </div> : <p>No published evidence is attached to this record.</p>}
      </>
    }}</WorkspaceQuery>
  </Card>
}

export function Discovery({ category }) {
  const cache = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [filters, setFilters] = useState({})
  const [applied, setApplied] = useState({})
  const [selectedSources, setSelectedSources] = useState([])
  const [task, setTask] = useState(null)
  const [savedOnly, setSavedOnly] = useState(false)
  const [irrelevant, setIrrelevant] = useState(false)
  const [sort, setSort] = useState('recent')
  const [offset, setOffset] = useState(0)
  const [maximum, setMaximum] = useState(50)
  const [verification, setVerification] = useState('')
  const [opportunityType, setOpportunityType] = useState('')
  const [fromTask, setFromTask] = useState(false)
  const [added, setAdded] = useState('')
  const sources = useQuery({ queryKey: ['research-sources'], queryFn: ({ signal }) => api.researchSources(signal), retry: false })
  const companies = useQuery({ queryKey: ['directory', 'company-options'], queryFn: ({ signal }) => api.directory('companies', queryParams({ limit: 100 }), signal), retry: false })
  const directory = useQuery({
    queryKey: ['directory', category, applied, savedOnly, offset, irrelevant, sort, verification, opportunityType],
    queryFn: ({ signal }) => api.directory(category, queryParams({
      ...applied, ...(savedOnly ? { saved: true } : {}), offset, sort, show_irrelevant: irrelevant,
      verification, opportunity_category: opportunityType,
    }), signal), retry: false,
  })
  const tasks = useQuery({ queryKey: ['research-tasks'], queryFn: ({ signal }) => api.researchTasks(signal), retry: false })
  const currentTask = task ?? tasks.data?.tasks.find(active)?.id
  const progress = useQuery({
    queryKey: ['research-task', currentTask], queryFn: ({ signal }) => api.researchTask(currentTask, signal),
    enabled: !!currentTask, retry: false,
  })
  const found = useQuery({
    queryKey: ['research-results', currentTask], queryFn: ({ signal }) => api.researchResults(currentTask, signal),
    enabled: !!currentTask && !!progress.data && !active(progress.data), retry: false,
  })
  const startTask = (value) => {
    setTask(value.id)
    setFromTask(false)
    cache.setQueryData(['research-task', value.id], value)
    cache.invalidateQueries({ queryKey: ['research-tasks'] })
  }
  const search = useMutation({
    mutationFn: () => api.startResearch({ ...filtersFrom(filters), source_ids: selectedSources, category, maximum }),
    onSuccess: (value) => { setApplied(filtersFrom(filters)); setOffset(0); startTask(value) },
  })
  const records = fromTask && found.data ? found.data.records : directory.data?.records ?? []
  const names = Object.fromEntries((sources.data?.sources ?? []).map((source) => [source.id, source.title]))
  const select = (id) => setParams(id ? { record: id } : {})
  const [heading, description] = pages[category]
  return <>
    <PageHeading title={heading} description={description} />
    <div className="workspace-stack">
      <Card className="workspace-panel workspace-stack">
        <FiltersPanel category={category} values={filters} change={setFilters} />
        <div className="workspace-actions">
          <Button onClick={() => { setApplied(filtersFrom(filters)); setOffset(0); setFromTask(false) }}>Filter saved workspace</Button>
          {category === 'contacts' && <label>Verification <select value={verification} onChange={(event) => { setVerification(event.target.value); setOffset(0) }}>
            <option value="">Any</option>{['officially_published', 'public_professional_source', 'user_provided', 'unverified', 'conflicting', 'outdated']
              .map((value) => <option key={value} value={value}>{readable(value)}</option>)}
          </select></label>}
          {category === 'opportunities' && <label>Category <select value={opportunityType} onChange={(event) => { setOpportunityType(event.target.value); setOffset(0) }}>
            <option value="">Any</option>{['confirmed_vacancy', 'explicit_hiring_signal', 'potential_opportunity', 'unverified_lead']
              .map((value) => <option key={value} value={value}>{readable(value)}</option>)}
          </select></label>}
          <label>Sort <select value={sort} onChange={(event) => { setSort(event.target.value); setOffset(0) }}>
            <option value="recent">Recently checked</option><option value="name">Name or title</option><option value="published">Publication date</option>
          </select></label>
          <label><input type="checkbox" checked={savedOnly} onChange={(event) => { setSavedOnly(event.target.checked); setOffset(0); setFromTask(false) }} /> Saved only</label>
          {category === 'jobs' && <label><input type="checkbox" checked={irrelevant} onChange={(event) => { setIrrelevant(event.target.checked); setOffset(0) }} /> Include irrelevant</label>}
        </div>
        <details open>
          <summary>Public sources</summary>
          <WorkspaceQuery query={sources} name="public sources">{({ sources: items }) => (
            <div className="workspace-stack">
              {!items.length && <p>Add a company, then open its details to register a public board, page, or feed. <Link to="/companies">Open Companies</Link></p>}
              {items.length > 0 && <div className="workspace-actions">
                {items.map((item) => <label className="resume-suggestion" key={item.id}>
                  <input type="checkbox" checked={selectedSources.includes(item.id)} onChange={(event) => setSelectedSources(
                    event.target.checked ? [...selectedSources, item.id].slice(0, 10) : selectedSources.filter((id) => id !== item.id)
                  )} /> {item.title}
                </label>)}
              </div>}
              <div className="workspace-actions">
                <Button className="workspace-primary" disabled={!selectedSources.length || search.isPending}
                  onClick={() => search.mutate()}><Search size={15} /> Search selected sources</Button>
                <label>Maximum results <input className="discovery-number" type="number" min={1} max={100} value={maximum}
                  onChange={(event) => setMaximum(Math.min(100, Math.max(1, Number(event.target.value))))} /></label>
              </div>
              <p>Search covers the selected company boards and pages.</p>
            </div>
          )}</WorkspaceQuery>
        </details>
        <PlanPanel apply={(plan) => { const { category: kind, maximum: count, ...options } = plan
          setFilters(options); setMaximum(count); setAdded(kind === category ? 'Review the suggested filters and select sources.' :
            'Suggested category is ' + pages[kind][0] + '. Confirm the filters for this page before searching.') }} />
        <ActionMessage error={search.error} notice={added} />
      </Card>
      {['companies', 'startups', 'contacts'].includes(category) && <Card className="workspace-panel">
        <details><summary>{category === 'contacts' ? 'Add public contact' : 'Add a company'}</summary>
          <RecordForm category={detailsKind(category)} companies={companies.data?.records ?? []} done={(record) => {
            select(record.id)
            setAdded('Record added to your workspace.')
          }} />
        </details>
      </Card>}
      {currentTask && <ResearchProgress key={currentTask} id={currentTask} sources={names} finished={() => {
        setTask(null)
        setFromTask(false)
        cache.invalidateQueries({ queryKey: ['research-tasks'] })
      }} />}
      {!currentTask && tasks.data?.tasks.some((item) => item.parameters.category === category) && (
        <Card className="workspace-panel">
          <details><summary>Recent research tasks</summary><ul className="workspace-stack">
            {tasks.data.tasks.filter((item) => item.parameters.category === category).slice(0, 5).map((item) => (
              <li key={item.id}><Button onClick={() => { setTask(item.id); setFromTask(false) }}>
                {readable(item.status)} · {dateOnly(item.created_at)} · {item.results.length} results
              </Button></li>
            ))}
          </ul></details>
        </Card>
      )}
      <Card className="workspace-panel workspace-stack">
        <div className="discovery-heading">
          <h2>{fromTask ? 'Research results' : 'Workspace records'}</h2>
          {found.data && <Button onClick={() => setFromTask(!fromTask)}>{fromTask ? 'Show workspace' : 'Show research results'}</Button>}
        </div>
        <WorkspaceQuery query={directory} name="workspace records">{() => records.length ? (
          <ul className="discovery-records">{records.map((item) => <li key={item.id}>
            <button type="button" className="discovery-row" onClick={() => select(item.id)}>
              <strong>{recordName(item)}</strong>
              <span>{[item.company_name, item.designation, item.location, readable(item.category), readable(item.vacancy)].filter(Boolean).join(' · ')}</span>
              <small>{readable(item.verification)}{item.saved ? ' · Saved' : ''}</small>
            </button>
          </li>)}</ul>
        ) : <p>No records match. Register a source or adjust your filters.</p>}</WorkspaceQuery>
        {!fromTask && !!directory.data?.total && <div className="workspace-actions">
          <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 30))}>Previous page</Button>
          <span>{offset + 1}–{Math.min(offset + 30, directory.data.total)} of {directory.data.total}</span>
          <Button disabled={offset + 30 >= directory.data.total} onClick={() => setOffset(offset + 30)}>Next page</Button>
        </div>}
      </Card>
      {params.has('record') && <RecordDetail key={params.get('record')} id={params.get('record')} category={category}
        sources={sources.data} startTask={startTask} close={() => select(null)} />}
    </div>
  </>
}

export function DiscoverySummary() {
  const summary = useQuery({ queryKey: ['research-summary'], queryFn: ({ signal }) => api.researchSummary(signal), retry: false })
  return <Card className="workspace-panel workspace-stack">
    <h2>Career research</h2>
    <WorkspaceQuery query={summary} name="research summary">{({ counts, recent }) => <>
      <dl className="discovery-stats">{Object.entries(counts).map(([key, count]) => <div key={key}>
        <dt>{readable(key)}</dt><dd>{count}</dd>
      </div>)}</dl>
      {recent.length > 0 && <ul>{recent.map((task) => <li key={task.id}>
        {readable(task.parameters.category)} · {readable(task.status)} · {dateOnly(task.created_at)}
      </li>)}</ul>}
    </>}</WorkspaceQuery>
    <div className="workspace-actions">{Object.entries(paths).map(([key, path]) => <Link className="ui-button" key={key} to={path}>
      {key === 'jobs' ? 'Find jobs' : pages[key][0]}
    </Link>)}</div>
  </Card>
}
