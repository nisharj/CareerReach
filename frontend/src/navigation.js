import {
  Bell, Building2, BriefcaseBusiness, Compass, Contact, FileText, Gauge,
  Inbox, LayoutGrid, Send, Settings, Sparkles, UserRound, Activity,
} from 'lucide-react'

export const navigation = [
  { title: 'Workspace', items: [
    { path: '/', label: 'Overview', icon: LayoutGrid },
    { path: '/assistant', label: 'AI Assistant', icon: Sparkles },
    { path: '/discover', label: 'Jobs', icon: Compass },
    { path: '/startups', label: 'Startups', icon: Building2 },
    { path: '/companies', label: 'Companies', icon: Building2 },
    { path: '/contacts', label: 'Hiring Contacts', icon: Contact },
    { path: '/opportunities', label: 'Hidden Opportunities', icon: Compass },
    { path: '/outreach', label: 'Outreach', icon: Send },
    { path: '/inbox', label: 'Inbox', icon: Inbox },
    { path: '/applications', label: 'Applications', icon: BriefcaseBusiness },
  ] },
  { title: 'Career', items: [
    { path: '/resumes', label: 'Resumes', icon: FileText },
    { path: '/skills', label: 'Skill Insights', icon: Gauge },
    { path: '/reminders', label: 'Reminders', icon: Bell },
    { path: '/activity', label: 'Activity', icon: Activity },
    { path: '/profile', label: 'Profile', icon: UserRound },
  ] },
  { title: 'System', items: [{ path: '/settings', label: 'Settings', icon: Settings }] },
]

export const modules = navigation.flatMap((group) => group.items)
