import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, FileText } from 'lucide-react'
import { Link } from 'react-router'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { makeDraft, ProfileFields, serializeDraft } from './ProfilePage'
import { ActionMessage, PageHeading } from './shared'

const stages = ['Upload resume', 'Analyze resume', 'Complete missing information', 'Review and confirm']

export function formatFact(value) {
  if (typeof value === 'string') return value
  return Object.values(value).filter(Boolean).join(' · ')
}

function Question({ question, draft, update }) {
  const [group, key] = question.field.split('.')
  return (
    <label><span>{question.label}</span>
      <input maxLength={250} value={(key ? draft[group][key] : draft[group]) ?? ''}
        onChange={(event) => update(question.field, event.target.value)} />
    </label>
  )
}

export function Onboarding({ state }) {
  const client = useQueryClient()
  const [draft, setDraft] = useState(() => makeDraft(state.draft))
  const [file, setFile] = useState(null)
  const [saved, setSaved] = useState('')
  const [questions, setQuestions] = useState(state.questions)
  const [approved, setApproved] = useState(false)
  const resumes = useQuery({
    queryKey: ['resumes'], queryFn: ({ signal }) => api.resumes(signal), enabled: state.stage === 1, retry: false,
  })
  const mutation = useMutation({
    mutationFn: async ({ action, stage, resumeId, online }) => {
      if (action === 'upload') {
        const resume = await api.upload(file)
        return api.startOnboarding(resume.id)
      }
      if (action === 'start') return api.startOnboarding(resumeId)
      if (action === 'analyze') return api.analyzeOnboarding(state.revision, online)
      if (action === 'confirm') return api.confirmOnboarding(state.revision, serializeDraft(draft))
      return api.saveOnboarding(state.revision, stage, serializeDraft(draft))
    },
    onSuccess: (result, { action, stage }) => {
      if (action === 'confirm') {
        client.setQueryData(['profile'], result)
        client.invalidateQueries({ queryKey: ['resumes'] })
        client.setQueryData(['onboarding'], (previous) => ({ ...previous, completed: true }))
        client.invalidateQueries({ queryKey: ['onboarding'] })
        return
      }
      client.setQueryData(['onboarding'], result)
      if (action === 'analyze') setDraft(makeDraft(result.draft))
      if (stage !== state.stage || action === 'analyze') setQuestions(result.questions)
      setSaved(action === 'save' && stage === state.stage ? 'Progress saved.' : '')
    },
    onError: () => {
      client.invalidateQueries({ queryKey: ['resumes'] })
    },
  })
  const act = (action, more) => {
    setSaved('')
    mutation.mutate({ action, ...more })
  }
  const busy = mutation.isPending
  const target = state.stage
  const updateQuestion = (field, value) => {
    const [group, key] = field.split('.')
    setDraft((old) => key ? { ...old, [group]: { ...old[group], [key]: value } } : { ...old, [group]: value })
  }

  return (
    <>
      <PageHeading title="Set up your career profile" description="Start with a resume or enter your details manually." />
      <ol className="onboarding-steps" aria-label="Onboarding stages">
        {stages.map((label, index) => (
          <li key={label} aria-current={target === index + 1 ? 'step' : undefined}>
            <span>{target > index + 1 ? <Check size={14} /> : index + 1}</span>{label}
          </li>
        ))}
      </ol>
      <form className="workspace-stack" onSubmit={(event) => {
        event.preventDefault()
        if (target === 1) act('upload')
        else if (target === 4 && approved) act('confirm')
        else if (target === 3) act('save', { stage: 4 })
      }}>
        <fieldset className="workspace-stack" disabled={busy}>
          <Card className="workspace-panel workspace-stack">
            <h2>{stages[target - 1]}</h2>
            {target === 1 && (
              <>
                <p>Upload a PDF or DOCX up to 8 MiB. CareerReach extracts text on this device.</p>
                <div className="workspace-actions">
                  <input aria-label="Onboarding resume" type="file" accept=".pdf,.docx"
                    onChange={(event) => setFile(event.target.files[0])} />
                  <Button type="submit" className="workspace-primary" disabled={!file}>Upload and continue <ArrowRight size={16} /></Button>
                  <Button onClick={() => act('start', { resumeId: null })}>Continue without a resume</Button>
                </div>
                {resumes.data?.resumes.length > 0 && (
                  <label>Use an existing resume <select value="" onChange={(event) => act('start', { resumeId: event.target.value })}>
                    <option value="" disabled>Choose a resume</option>
                    {resumes.data.resumes.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
                  </select></label>
                )}
              </>
            )}
            {target === 2 && (
              <>
                <p>{state.extraction_status === 'manual' ? 'You can complete the profile yourself.'
                  : 'Local analysis looks for profile details in the resume text. Your resume stays on this device.'}</p>
                {state.extraction_status === 'pending'
                  ? <div className="workspace-stack">
                    <p>AI analysis sends resume text to AGY, which may process it online. Local analysis stays on this device.</p>
                    <div className="workspace-actions">
                      <Button className="workspace-primary" onClick={() => act('analyze', { online: false })}>Analyze locally</Button>
                      <Button onClick={() => act('analyze', { online: true })}>Allow AGY to analyze this resume</Button>
                    </div>
                    {busy && <p role="status">Analyzing your resume…</p>}
                  </div>
                  : <><p role="status">{state.facts.length ? 'Profile details are ready to review.' : 'There are no extracted details to apply.'}</p>
                    {state.extraction_status.startsWith('fallback_') && <p role="status">
                      {state.extraction_status === 'fallback_quota' ? 'AGY reached its quota.' :
                        state.extraction_status === 'fallback_invalid' ? 'AGY returned invalid profile data.' :
                          'AGY was unavailable or the task was cancelled.'} Local extraction was used.
                    </p>}
                    {state.extraction_status === 'no_text' && <p>This resume has no selectable text. Continue with manual entry.</p>}
                    <div><Button className="workspace-primary" onClick={() => act('save', { stage: 3 })}>Continue to questions</Button></div></>}
              </>
            )}
            {target === 3 && (
              <>
                <p>Answer what you know. You can leave questions blank and update your profile later.</p>
                <div className="workspace-fields">
                  {questions.map((question) => <Question key={question.field} question={question} draft={draft} update={updateQuestion} />)}
                </div>
                {questions.length === 0 && <p>No follow-up questions for this draft.</p>}
                <div className="workspace-actions">
                  <Button onClick={() => act('save', { stage: 2 })}>Back</Button>
                  <Button onClick={() => act('save', { stage: 3 })}>Save progress</Button>
                  <Button type="submit" className="workspace-primary">Continue to review</Button>
                </div>
              </>
            )}
            {target === 4 && <p>Correct or remove any details before confirming. Only the reviewed profile is saved.</p>}
          </Card>
          {target === 4 && (
            <>
              {state.facts.length > 0 && <Card className="workspace-panel workspace-stack">
                <h2>Resume evidence</h2>
                <details><summary>Show extracted information and source text</summary>
                  <ul className="onboarding-evidence">
                    {state.facts.map((fact, index) => <li key={index}>
                      <strong>{fact.field.replace('preferences.', '').replaceAll('_', ' ')} · {formatFact(fact.value)}</strong>
                      <p>{state.fields[fact.field]} · {fact.evidence}</p>
                    </li>)}
                  </ul>
                </details>
              </Card>}
              <ProfileFields draft={draft} setDraft={(value) => { setApproved(false); setDraft(value) }} />
              <label className="resume-suggestion">
                <input type="checkbox" checked={approved} onChange={(event) => setApproved(event.target.checked)} />
                I have reviewed this profile and want to save it.
              </label>
              <div className="workspace-actions">
                <Button onClick={() => { setApproved(false); act('save', { stage: 3 }) }}>Back to questions</Button>
                <Button onClick={() => act('save', { stage: 4 })}>Save progress</Button>
                <Button className="workspace-primary" type="submit" disabled={!approved}>Confirm profile</Button>
              </div>
            </>
          )}
        </fieldset>
        <ActionMessage error={mutation.error} notice={saved} />
        {!busy && <div><Link to="/?later=1" className="ui-button">Finish setup later</Link></div>}
        {mutation.error?.status === 409 && <div><Button onClick={() => window.location.reload()}>Reload saved progress</Button></div>}
      </form>
    </>
  )
}

export function WorkspaceSummary({ state }) {
  if (!state?.completed) return null
  return (
    <Card className="workspace-panel workspace-stack">
      <h2>Profile and resumes</h2>
      <label>Profile completeness · {state.completeness}%
        <progress value={state.completeness} max={100} aria-label="Profile completeness" />
      </label>
      {state.questions.length > 0 && <p>{state.questions.length} profile questions remain.</p>}
      {state.questions.length > 0 && <ul className="workspace-missing">
        {state.questions.map(({ field, label }) => <li key={field}>{label}</li>)}
      </ul>}
      <p>{state.default_resume ? <>Default resume · <strong>{state.default_resume.title}</strong></> : 'No default resume selected.'}</p>
      <div className="workspace-actions">
        <Link to="/profile" className="ui-button">{state.questions.length ? 'Complete profile' : 'Edit profile'}</Link>
        <Link to="/resumes" className="ui-button"><FileText size={16} /> Manage resumes</Link>
      </div>
    </Card>
  )
}
