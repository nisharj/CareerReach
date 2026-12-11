import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, Star, Trash2, Upload } from 'lucide-react'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ActionMessage, PageHeading, WorkspaceQuery } from './shared'
import { formatFact } from './Onboarding'

const maxFile = 8 * 1024 * 1024

function ResumeUpload({ onUpload }) {
  const [validation, setValidation] = useState(null)
  const controller = useRef(null)
  const upload = useMutation({
    mutationFn: ({ file, signal }) => api.upload(file, signal),
    onSuccess: onUpload,
    onError: (error) => { if (error.name === 'AbortError') setValidation(new Error('Upload cancelled.')) },
    onSettled: () => { controller.current = null },
  })

  function submit(event) {
    event.preventDefault()
    const input = event.currentTarget.elements.resumeFile
    const file = input.files[0]
    if (!file || !/\.(pdf|docx)$/i.test(file.name) || !file.size || file.size > maxFile) {
      setValidation(new Error('Choose a nonempty PDF or DOCX up to 8 MiB.'))
      return
    }
    setValidation(null)
    const request = new AbortController()
    controller.current = request
    upload.mutate({ file, signal: request.signal }, { onSuccess: () => { input.value = '' } })
  }

  return (
    <Card className="workspace-panel resume-upload">
      <form onSubmit={submit} className="workspace-stack">
        <h2>Upload a resume</h2>
        <p>PDF or DOCX, up to 8 MiB. CareerReach extracts text locally for review.</p>
        <div className="workspace-actions">
          <input aria-label="Resume file" name="resumeFile" type="file" accept=".pdf,.docx"
            disabled={upload.isPending} onChange={() => { setValidation(null); upload.reset() }} />
          <Button type="submit" className="workspace-primary" disabled={upload.isPending}>
            <Upload size={16} /> {upload.isPending ? 'Processing…' : 'Upload resume'}
          </Button>
          {upload.isPending && <Button onClick={() => controller.current?.abort()}>Cancel upload</Button>}
        </div>
        <ActionMessage error={validation || (upload.error?.name === 'AbortError' ? null : upload.error)}
          notice={upload.isSuccess ? 'Resume added to your library.' : ''} />
      </form>
    </Card>
  )
}

function ResumeReview({ resume }) {
  const [selected, setSelected] = useState([])
  const client = useQueryClient()
  const profile = useQuery({ queryKey: ['profile'], queryFn: ({ signal }) => api.profile(signal), retry: false })
  const approval = useMutation({
    mutationFn: () => api.approve(resume.id, selected, resume.profile_revision),
    onSuccess: (result) => {
      client.setQueryData(['profile'], result)
      client.invalidateQueries({ queryKey: ['resume', resume.id] })
      client.invalidateQueries({ queryKey: ['onboarding'] })
      setSelected([])
    },
  })
  const fieldNames = { email: 'Email', skills: 'Skill', links: 'Link' }

  return (
    <section className="workspace-stack resume-review">
      <h3>Review suggested updates</h3>
      <p>Select the facts you want to apply to your profile. Each suggestion comes from the extracted text.</p>
      <WorkspaceQuery query={profile} name="current profile">
        {({ profile: current }) => (
          <>
            <fieldset className="workspace-stack" disabled={approval.isPending}>
              {resume.suggestions.map(({ id, field, value, evidence, status, current: existing }) => (
                <label className="resume-suggestion" key={id}>
                  <input type="checkbox" checked={selected.includes(id)} onChange={(event) => {
                    approval.reset()
                    setSelected(event.target.checked ? [...selected, id] : selected.filter((item) => item !== id))
                  }} />
                  <span>
                    <strong>{fieldNames[field] ?? field.replace('preferences.', '').replaceAll('_', ' ')} · {formatFact(value)}</strong>
                    <small>{evidence}</small>
                    <small>{status}{existing ? ' · Saved value: ' + formatFact(existing) : ''}</small>
                  </span>
                </label>
              ))}
            </fieldset>
            <div><Button className="workspace-primary" disabled={!selected.length || approval.isPending}
              onClick={() => approval.mutate()}>{approval.isPending ? 'Applying…' : 'Approve selected updates'}</Button></div>
          </>
        )}
      </WorkspaceQuery>
      <ActionMessage error={approval.error} notice={approval.isSuccess ? 'Selected updates saved to your profile.' : ''} />
      {approval.error?.status === 409 && (
        <div><Button onClick={() => {
          setSelected([])
          approval.reset()
          profile.refetch()
          client.invalidateQueries({ queryKey: ['resume', resume.id] })
        }}>Reload profile for review</Button></div>
      )}
    </section>
  )
}

function ResumeDetail({ resume, onDelete }) {
  const [title, setTitle] = useState(resume.title)
  const [tags, setTags] = useState(resume.tags.join(', '))
  const [confirming, setConfirming] = useState(false)
  const [notice, setNotice] = useState('')
  const client = useQueryClient()
  const mutation = useMutation({
    mutationFn: async ({ action, payload }) => {
      if (action === 'save') return api.updateResume(resume.id, payload)
      if (action === 'default') return api.defaultResume(resume.id)
      if (action === 'delete') return api.deleteResume(resume.id)
      const blob = await api.downloadResume(resume.id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = resume.filename
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      return null
    },
    onSuccess: (_result, { action }) => {
      if (action === 'delete') onDelete()
      if (action !== 'download') {
        client.invalidateQueries({ queryKey: ['resumes'] })
        client.invalidateQueries({ queryKey: ['resume', resume.id] })
        client.invalidateQueries({ queryKey: ['onboarding'] })
      }
      setNotice({ save: 'Resume details saved.', default: 'Default resume updated.', download: 'Download started.' }[action] ?? '')
    },
  })

  return (
    <Card className="workspace-panel workspace-stack">
      <div className="section-heading">
        <div><h2>{resume.title}</h2><p className="resume-filename">{resume.filename}</p></div>
        {resume.is_default && <span className="resume-badge">Default</span>}
      </div>
      <form onSubmit={(event) => {
        event.preventDefault()
        mutation.mutate({ action: 'save', payload: { title, tags: tags.split(',').map((tag) => tag.trim()).filter(Boolean) } })
      }} className="workspace-stack">
        <fieldset className="workspace-fields" disabled={mutation.isPending}>
          <label><span>Display name</span><input value={title} onChange={(event) => setTitle(event.target.value)}
            required maxLength={160} /></label>
          <label><span>Tags (comma-separated)</span><input value={tags} onChange={(event) => setTags(event.target.value)}
            maxLength={500} placeholder="Java, Full-stack" /></label>
        </fieldset>
        <div className="workspace-actions">
          <Button type="submit" disabled={mutation.isPending}>Save resume details</Button>
          <Button disabled={mutation.isPending || resume.is_default} onClick={() => mutation.mutate({ action: 'default' })}>
            <Star size={16} /> Set as default
          </Button>
          <Button disabled={mutation.isPending} onClick={() => mutation.mutate({ action: 'download' })}>
            <Download size={16} /> Download
          </Button>
          <Button disabled={mutation.isPending} onClick={() => setConfirming(true)}><Trash2 size={16} /> Delete resume</Button>
        </div>
      </form>
      {confirming && (
        <div className="workspace-confirm">
          <p>Remove this resume from the library? Profile updates you already approved will remain saved.</p>
          <Button disabled={mutation.isPending} onClick={() => mutation.mutate({ action: 'delete' })}>Confirm resume deletion</Button>
          <Button onClick={() => setConfirming(false)}>Cancel</Button>
        </div>
      )}
      <ActionMessage error={mutation.error} notice={notice} />
      <details className="resume-metadata">
        <summary>Document metadata</summary>
        <dl><dt>Type</dt><dd>{resume.mime === 'application/pdf' ? 'PDF' : 'DOCX'}</dd>
          <dt>Size</dt><dd>{resume.size.toLocaleString()} bytes</dd>
          <dt>Added</dt><dd>{resume.created_at.slice(0, 10)}</dd>
          <dt>SHA-256</dt><dd>{resume.sha256}</dd></dl>
      </details>
      <section className="workspace-stack">
        <h3>Extracted text preview</h3>
        {resume.text
          ? <pre className="resume-preview" aria-label="Extracted resume text" tabIndex={0}>{resume.text}</pre>
          : <p>No selectable text was found. You can enter your profile details manually.</p>}
      </section>
      {resume.suggestions.length ? <ResumeReview resume={resume} /> : <p>No profile suggestions were detected.</p>}
    </Card>
  )
}

function ResumeSelection({ id, onDelete }) {
  const detail = useQuery({ queryKey: ['resume', id], queryFn: ({ signal }) => api.resume(id, signal), retry: false })
  return <WorkspaceQuery query={detail} name="resume">{(resume) => <ResumeDetail resume={resume} onDelete={onDelete} />}</WorkspaceQuery>
}

export function ResumesPage() {
  const [selected, setSelected] = useState(null)
  const [notice, setNotice] = useState('')
  const client = useQueryClient()
  const list = useQuery({ queryKey: ['resumes'], queryFn: ({ signal }) => api.resumes(signal), retry: false })

  return (
    <>
      <PageHeading title="Resumes" description="Manage your documents, preview extracted text, and choose a default resume." />
      <div className="workspace-stack">
        <ResumeUpload onUpload={(resume) => {
          setNotice('')
          setSelected(resume.id)
          client.invalidateQueries({ queryKey: ['resumes'] })
        }} />
        <ActionMessage notice={notice} />
        <WorkspaceQuery query={list} name="resume library">
          {({ resumes }) => (
            <div className="resume-layout">
              <Card className="workspace-panel workspace-stack">
                <h2>Library</h2>
                {resumes.length ? (
                  <ul className="resume-list">
                    {resumes.map((resume) => (
                      <li key={resume.id}>
                        <Button className="resume-row" aria-pressed={selected === resume.id} onClick={() => setSelected(resume.id)}>
                          <FileText size={18} />
                          <span><strong>{resume.title}</strong><small>{resume.tags.join(' · ') || resume.filename}</small></span>
                          {resume.is_default && <span className="resume-badge">Default</span>}
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : <p>No resumes yet. Upload a PDF or DOCX to begin.</p>}
              </Card>
              {selected && <ResumeSelection key={selected} id={selected} onDelete={() => {
                setSelected(null)
                setNotice('Resume deleted.')
              }} />}
            </div>
          )}
        </WorkspaceQuery>
      </div>
    </>
  )
}
