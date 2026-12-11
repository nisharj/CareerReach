import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Save, Trash2 } from 'lucide-react'

import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ActionMessage, PageHeading, WorkspaceQuery } from './shared'

const contact = { name: 'Full name', email: 'Email', phone: 'Phone', location: 'Location', summary: 'Summary' }
const preferences = {
  roles: 'Target roles', locations: 'Preferred locations', work_arrangement: 'Work arrangement',
  availability: 'Availability', employment_type: 'Employment type', relocation: 'Willingness to relocate',
  salary_expectations: 'Salary expectations (optional)', notes: 'Preferences notes',
}
const sections = [
  ['education', 'Education', 'education entry', {
    institution: 'Institution', qualification: 'Qualification', field: 'Field of study', start: 'Start',
    end: 'End', grade: 'Grade', notes: 'Education notes',
  }, ['institution']],
  ['skills', 'Skills', 'skill', { name: 'Skill name', level: 'Level', evidence: 'Evidence' }, ['name']],
  ['projects', 'Projects', 'project', {
    name: 'Project name', description: 'Description', technologies: 'Technologies', url: 'Project URL',
  }, ['name']],
  ['experience', 'Experience', 'experience entry', {
    organization: 'Organization', role: 'Role', start: 'Start', end: 'End', description: 'Description',
  }, ['organization', 'role']],
  ['certifications', 'Certifications', 'certification', {
    name: 'Certification name', issuer: 'Issuer', date: 'Date', url: 'Credential URL',
  }, ['name']],
  ['achievements', 'Achievements', 'achievement', { name: 'Achievement', description: 'Description' }, ['name']],
  ['links', 'Links', 'link', { label: 'Link label', url: 'Link URL' }, ['label', 'url']],
]

const multiline = new Set(['summary', 'notes', 'description', 'evidence'])

function Fields({ labels, current, onChange, required = [] }) {
  return (
    <div className="workspace-fields">
      {Object.entries(labels).map(([name, label]) => {
        const props = {
          value: current[name] ?? '',
          onChange: (event) => onChange({ ...current, [name]: event.target.value || (name === 'url' ? null : '') }),
          required: required.includes(name),
        }
        return (
          <label className={multiline.has(name) ? 'wide-field' : undefined} key={name}>
            <span>{label}</span>
            {multiline.has(name)
              ? <textarea {...props} rows={3} maxLength={3000} />
              : <input {...props} type={name === 'url' || name === 'email' ? name : 'text'} maxLength={name === 'url' ? 2083 : 250} />}
          </label>
        )
      })}
    </div>
  )
}

function Section({ title, singular, labels, required, entries, onChange }) {
  return (
    <Card className="workspace-panel">
      <div className="section-heading">
        <h2>{title}</h2>
        <Button onClick={() => onChange([...entries, { key: crypto.randomUUID(), fields: {} }])}>
          <Plus size={16} /> Add {singular}
        </Button>
      </div>
      {entries.length === 0 && <p>No {title.toLowerCase()} added.</p>}
      {entries.map(({ key, fields }, index) => (
        <fieldset key={key} className="workspace-entry">
          <legend>{title} {index + 1}</legend>
          <Fields labels={labels} current={fields} required={required}
            onChange={(changed) => onChange(entries.map((entry) => entry.key === key ? { key, fields: changed } : entry))} />
          <Button className="entry-remove" onClick={() => onChange(entries.filter((entry) => entry.key !== key))}>
            Remove {singular}
          </Button>
        </fieldset>
      ))}
    </Card>
  )
}

export function makeDraft(profile) {
  const draft = { ...profile, preferences: profile?.preferences ?? {} }
  for (const [name] of sections) {
    draft[name] = (profile?.[name] ?? []).map((fields) => ({ key: crypto.randomUUID(), fields }))
  }
  return draft
}

export function serializeDraft(draft) {
  const profile = { ...draft }
  for (const [name] of sections) profile[name] = draft[name].map((entry) => entry.fields)
  return profile
}

export function ProfileFields({ draft, setDraft }) {
  return (
    <>
    <Card className="workspace-panel">
      <h2>Personal details</h2>
      <Fields labels={contact} current={draft} onChange={setDraft} />
    </Card>
    {sections.map(([name, title, singular, labels, required]) => (
      <Section key={name} title={title} singular={singular} labels={labels} required={required}
        entries={draft[name]} onChange={(entries) => setDraft({ ...draft, [name]: entries })} />
    ))}
    <Card className="workspace-panel">
      <h2>Career preferences</h2>
      <Fields labels={preferences} current={draft.preferences}
        onChange={(value) => setDraft({ ...draft, preferences: value })} />
    </Card>
    </>
  )
}

function ProfileEditor({ initial }) {
  const client = useQueryClient()
  const [draft, setDraft] = useState(() => makeDraft(initial.profile))
  const [revision, setRevision] = useState(initial.revision)
  const [confirming, setConfirming] = useState(false)
  const [notice, setNotice] = useState('')
  const save = useMutation({
    mutationFn: (profile) => api.saveProfile(profile, revision),
    onSuccess: (result) => {
      client.setQueryData(['profile'], result)
      setRevision(result.revision)
      setNotice('Profile saved.')
    },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteProfile(revision),
    onSuccess: (result) => {
      client.setQueryData(['profile'], result)
      setDraft(makeDraft(null))
      setRevision(null)
      setConfirming(false)
      setNotice('Profile deleted.')
    },
  })
  const busy = save.isPending || remove.isPending

  function submit(event) {
    event.preventDefault()
    setNotice('')
    remove.reset()
    save.mutate(serializeDraft(draft))
  }

  return (
    <form onSubmit={submit} className="workspace-stack">
      {!revision && <p className="workspace-hint">No profile saved. Add the details you want to keep.</p>}
      <fieldset disabled={busy} className="workspace-stack">
        <ProfileFields draft={draft} setDraft={setDraft} />
        <div className="workspace-actions">
          <Button type="submit" className="workspace-primary"><Save size={16} /> {busy ? 'Working…' : 'Save profile'}</Button>
          {revision && <Button onClick={() => setConfirming(true)}><Trash2 size={16} /> Delete profile</Button>}
        </div>
        {confirming && (
          <div className="workspace-confirm">
            <p>Delete your saved candidate profile? Your resume library will remain available.</p>
            <Button onClick={() => { setNotice(''); save.reset(); remove.mutate() }}>Confirm profile deletion</Button>
            <Button onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        )}
      </fieldset>
      <ActionMessage error={save.error || remove.error} notice={notice} />
      {(save.error?.status === 409 || remove.error?.status === 409) && (
        <Button onClick={async () => {
          try {
            const result = await client.fetchQuery({ queryKey: ['profile'], queryFn: ({ signal }) => api.profile(signal) })
            setDraft(makeDraft(result.profile)); setRevision(result.revision); setConfirming(false)
            save.reset(); remove.reset()
          } catch { setNotice('Could not reload the profile.') }
        }}>Reload saved profile and discard edits</Button>
      )}
    </form>
  )
}

export function ProfilePage() {
  const query = useQuery({ queryKey: ['profile'], queryFn: ({ signal }) => api.profile(signal), retry: false })
  return (
    <>
      <PageHeading title="Profile" description="Keep the career details you want to reuse in one private profile." />
      <WorkspaceQuery query={query} name="profile">
        {(initial) => <ProfileEditor initial={initial} />}
      </WorkspaceQuery>
    </>
  )
}
