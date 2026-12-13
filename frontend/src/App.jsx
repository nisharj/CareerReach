import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, ArrowRight, BriefcaseBusiness, CircleAlert, Database, Layers3, Menu,
  PanelLeftClose, PanelLeftOpen, RefreshCw, X,
} from 'lucide-react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router'

import { api } from './api'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { modules, navigation } from './navigation'
import { usePreferences } from './preferences'
import { ProfilePage } from './workspace/ProfilePage'
import { ResumesPage } from './workspace/ResumesPage'
import { Onboarding, WorkspaceSummary } from './workspace/Onboarding'
import { AssistantPage } from './workspace/AssistantPage'
import { AgySettings } from './workspace/AgySettings'
import { AiHistory, AiOverview } from './workspace/AiHistory'
import { Discovery, DiscoverySummary } from './workspace/Discovery'
import { PageHeading } from './workspace/shared'

const poll = { retry: false, refetchInterval: 15000 }

function useServiceStatus() {
  const health = useQuery({ ...poll, queryKey: ['health'], queryFn: ({ signal }) => api.health(signal) })
  const ready = useQuery({ ...poll, queryKey: ['ready'], queryFn: ({ signal }) => api.readiness(signal) })
  return { health, ready }
}

function status(query, expected, positive, negative) {
  if (query.isPending) return { label: 'Checking…', tone: 'pending' }
  if (query.isError || query.data?.status !== expected) return { label: negative, tone: 'negative' }
  return { label: positive, tone: 'positive' }
}

function Status({ value }) {
  return <span className={'status ' + value.tone}><span aria-hidden="true" />{value.label}</span>
}

function Sidebar({ collapsed, toggleSidebar, mobileOpen, closeMobile }) {
  return (
    <aside id="workspace-navigation" className={'sidebar' + (mobileOpen ? ' mobile-open' : '')}>
      <div className="sidebar-brand">
        <Link className="brand" to="/" aria-label="CareerReach overview" onClick={closeMobile}>
          <span className="brand-icon"><BriefcaseBusiness size={19} /></span>
          <span className="brand-name">CareerReach</span>
        </Link>
        <Button
          className="icon-button sidebar-toggle"
          onClick={toggleSidebar}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
        </Button>
        <Button className="icon-button mobile-toggle" onClick={closeMobile} aria-label="Close navigation">
          <X size={19} />
        </Button>
      </div>
      <nav aria-label="Workspace">
        {navigation.map(({ title, items }) => (
          <div key={title} className="nav-group">
            <p>{title}</p>
            {items.map(({ path, label, icon: Icon }) => (
              <NavLink
                key={path} to={path} end className="nav-link" aria-label={label}
                title={collapsed ? label : undefined} onClick={closeMobile}
              >
                <Icon size={17} aria-hidden="true" /><span>{label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
    </aside>
  )
}

function ServiceCard({ icon: Icon, title, description, value }) {
  return (
    <Card className="service-card">
      <div className="service-top">
        <span className="service-icon"><Icon size={19} aria-hidden="true" /></span>
        <Status value={value} />
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
    </Card>
  )
}

function Overview({ health, ready }) {
  const location = useLocation()
  const onboarding = useQuery({
    queryKey: ['onboarding'], queryFn: ({ signal }) => api.onboarding(signal), retry: false,
  })
  if (onboarding.isPending) return <p role="status">Loading your workspace…</p>
  const incomplete = onboarding.isSuccess && !onboarding.data.completed
  if (incomplete && !new URLSearchParams(location.search).has('later')) {
    return <Onboarding state={onboarding.data} />
  }
  const isFetching = health.isFetching || ready.isFetching
  return (
    <>
      <PageHeading title="Overview" description="Check your local services and find your way around CareerReach." />
      <div className="workspace-section"><WorkspaceSummary state={onboarding.data} /></div>
      {incomplete && <Link to="/" className="ui-button">Resume profile setup</Link>}
      <section aria-labelledby="service-heading">
        <div className="section-heading">
          <h2 id="service-heading">System status</h2>
          <Button disabled={isFetching} onClick={() => { health.refetch(); ready.refetch() }}>
            <RefreshCw size={15} aria-hidden="true" />{isFetching ? 'Checking…' : 'Refresh'}
          </Button>
        </div>
        <div className="service-grid" aria-live="polite">
          <ServiceCard icon={Activity} title="Local server" description="CareerReach API"
            value={status(health, 'ok', 'Online', 'Unavailable')} />
          <ServiceCard icon={Database} title="Workspace storage" description="SQLite database and schema"
            value={status(ready, 'ready', 'Ready', 'Unavailable')} />
        </div>
        {(health.isError || ready.isError) && (
          <p className="inline-error" role="alert">
            <CircleAlert size={17} aria-hidden="true" />
            A local service is unavailable. Check the launcher and refresh.
          </p>
        )}
      </section>
      <div className="workspace-section"><AiOverview /></div>
      <div className="workspace-section"><DiscoverySummary /></div>

      <section className="workspace-section" aria-labelledby="workspace-heading">
        <div className="section-heading"><h2 id="workspace-heading">Career workspace</h2></div>
        <Card className="empty-card">
          <span className="empty-icon"><Layers3 size={24} aria-hidden="true" /></span>
          <h3>Candidate workspace</h3>
          <p>Keep your career details and resume versions together.</p>
          <Link to="/profile" className="ui-button">Open profile <ArrowRight size={15} aria-hidden="true" /></Link>
          <Link to="/settings" className="ui-button">Open settings <ArrowRight size={15} aria-hidden="true" /></Link>
        </Card>
      </section>
    </>
  )
}

function SettingsPage() {
  const theme = usePreferences((state) => state.theme)
  const setTheme = usePreferences((state) => state.setTheme)
  const system = useQuery({ ...poll, queryKey: ['system'], queryFn: ({ signal }) => api.system(signal) })
  return (
    <>
      <PageHeading title="Settings" description="Manage your appearance and inspect this CareerReach instance." />
      <Card className="settings-card">
        <h2>Appearance</h2>
        <div className="setting-row">
          <label htmlFor="theme">Theme</label>
          <select id="theme" value={theme} onChange={(event) => setTheme(event.target.value)}>
            <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
          </select>
        </div>
      </Card>
      <AgySettings />
      <Card className="settings-card">
        <h2>System information</h2>
        {system.isPending && <p role="status">Loading system information…</p>}
        {system.isError && (
          <div className="inline-error" role="alert">
            System information is unavailable.
            <Button onClick={() => system.refetch()}>Retry</Button>
          </div>
        )}
        {system.isSuccess && (
          <dl>
            <div className="setting-row"><dt>Application version</dt><dd>{system.data.version}</dd></div>
            <div className="setting-row"><dt>Loopback port</dt><dd>{system.data.port}</dd></div>
            <div className="setting-row"><dt>Storage engine</dt><dd>{system.data.database}</dd></div>
            <div className="setting-row"><dt>Live email sending</dt><dd>{system.data.email_sending ? 'Enabled' : 'Disabled'}</dd></div>
          </dl>
        )}
      </Card>
    </>
  )
}

function ModulePlaceholder({ name, icon: Icon }) {
  return (
    <>
      <PageHeading title={name} description="This module is planned for a later phase." />
      <Card className="empty-card">
        <span className="empty-icon"><Icon size={24} aria-hidden="true" /></span>
        <h2>{name} is unavailable</h2>
        <Link className="ui-button" to="/">Back to overview</Link>
      </Card>
    </>
  )
}

export function App() {
  const { theme, collapsed, toggleSidebar } = usePreferences()
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const services = useServiceStatus()
  const current = modules.find((module) => module.path === location.pathname)
  const pageTitle = current?.label ?? 'Page unavailable'

  useEffect(() => {
    document.title = pageTitle + ' · CareerReach'
  }, [pageTitle])

  useEffect(() => {
    const preference = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      document.documentElement.dataset.theme = theme === 'system' ? (preference.matches ? 'dark' : 'light') : theme
    }
    applyTheme()
    preference.addEventListener('change', applyTheme)
    return () => preference.removeEventListener('change', applyTheme)
  }, [theme])

  return (
    <div
      className={'app-shell' + (collapsed ? ' collapsed' : '')}
      onKeyDown={(event) => { if (event.key === 'Escape') setMobileOpen(false) }}
    >
      <a className="skip-link" href="#main">Skip to content</a>
      <Sidebar collapsed={collapsed} toggleSidebar={toggleSidebar} mobileOpen={mobileOpen}
        closeMobile={() => setMobileOpen(false)} />
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <Button className="icon-button mobile-toggle" onClick={() => setMobileOpen(!mobileOpen)}
              aria-label="Toggle navigation" aria-expanded={mobileOpen} aria-controls="workspace-navigation">
              <Menu size={19} />
            </Button>
            <span className="breadcrumb-root">Workspace</span><span aria-hidden="true">/</span>
            <strong>{pageTitle}</strong>
          </div>
          <Status value={status(services.health, 'ok', 'Local server online', 'Local server unavailable')} />
        </header>
        <main id="main" tabIndex={-1}>
          <Routes>
            <Route path="/" element={<Overview {...services} />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/resumes" element={<ResumesPage />} />
            <Route path="/assistant" element={<AssistantPage />} />
            <Route path="/activity" element={<AiHistory />} />
            <Route path="/discover" element={<Discovery key="jobs" category="jobs" />} />
            <Route path="/jobs" element={<Discovery key="jobs" category="jobs" />} />
            {['companies', 'startups', 'contacts', 'opportunities'].map((category) => (
              <Route key={category} path={'/' + category} element={<Discovery key={category} category={category} />} />
            ))}
            {modules.filter(({ path }) => !['/', '/settings', '/profile', '/resumes', '/assistant', '/activity', '/discover',
              '/companies', '/startups', '/contacts', '/opportunities'].includes(path)).map(({ path, label, icon }) => (
              <Route key={path} path={path} element={<ModulePlaceholder name={label} icon={icon} />} />
            ))}
            <Route path="*" element={
              <><PageHeading title="Page unavailable" description="This address is outside the workspace." />
                <Link className="ui-button" to="/">Back to overview</Link></>
            } />
          </Routes>
        </main>
      </div>
    </div>
  )
}
