import { useEffect, useState } from 'react'
import { Activity, AppWindow, FileText, MessageCircle, Send, ShieldCheck } from 'lucide-react'
import { api, ApiError } from './http'
import { LoginCard, Shell, type NavItem } from './ui/shell'
import Overview from './pages/Overview'
import Conversations from './pages/Conversations'
import Apps from './pages/Apps'
import Deliveries from './pages/Deliveries'
import Templates from './pages/Templates'
import Audit from './pages/Audit'

const PAGES: Record<string, [string, string]> = {
  overview: ['Overview', 'Connection to Meta and traffic in the last 24 hours.'],
  chats: ['Conversations', 'Every chat on the number, which module it belongs to, and replies by a person.'],
  apps: ['Apps', 'FITS modules that use the number: their keys, callback URLs and keywords.'],
  deliveries: ['Deliveries', 'Messages and statuses forwarded to the apps, with retries.'],
  templates: ['Templates', 'Message templates approved by Meta.'],
  audit: ['Audit log', 'Who signed in and changed what.'],
}

export default function App() {
  const [user, setUser] = useState<string | null>(null)
  const [checked, setChecked] = useState(false)
  const [error, setError] = useState('')
  const [page, setPage] = useState(() => location.hash.slice(1) || 'overview')
  const [unread, setUnread] = useState(0)

  useEffect(() => { api('/admin/api/me').then((d) => setUser(d.user)).catch(() => {}).finally(() => setChecked(true)) }, [])
  useEffect(() => { location.hash = page }, [page])
  useEffect(() => {
    if (!user) return
    const tick = () => api('/admin/api/overview').then((d) => setUnread(d.counts.unread)).catch(() => {})
    tick(); const t = setInterval(tick, 15000); return () => clearInterval(t)
  }, [user])

  if (!checked) return null
  if (!user) return <LoginCard product="WhatsApp service" error={error} onLogin={(u, p) =>
    api('/admin/api/login', { json: { username: u, password: p } }).then((d) => { setUser(d.user); setError('') })
      .catch((e: ApiError) => setError(e.message))} />

  const nav: NavItem[] = [
    { id: 'overview', label: 'Overview', icon: <Activity /> },
    { id: 'chats', label: 'Conversations', icon: <MessageCircle />, badge: unread },
    { id: 'apps', label: 'Apps', icon: <AppWindow /> },
    { id: 'deliveries', label: 'Deliveries', icon: <Send /> },
    { id: 'templates', label: 'Templates', icon: <FileText /> },
    { id: 'audit', label: 'Audit log', icon: <ShieldCheck /> },
  ]
  const [title, description] = PAGES[page] || PAGES.overview
  return (
    <Shell product="WhatsApp service" subtitle="FITS modules" nav={nav} active={page} onNav={setPage} user={user}
      onLogout={() => api('/admin/api/logout', { json: {} }).finally(() => setUser(null))} title={title} description={description}>
      {page === 'overview' && <Overview />}
      {page === 'chats' && <Conversations />}
      {page === 'apps' && <Apps />}
      {page === 'deliveries' && <Deliveries />}
      {page === 'templates' && <Templates />}
      {page === 'audit' && <Audit />}
    </Shell>
  )
}
