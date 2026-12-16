import { useEffect, useState, type ReactNode } from 'react'
import { LogOut, Moon, Sun } from 'lucide-react'
import { cn } from './utils'

export type NavItem = { id: string; label: string; icon: ReactNode; badge?: number }

/** The dashboard frame used by every FITS module: a compact sidebar, a page header, the page. */
export function Shell({
  product, subtitle, nav, active, onNav, user, onLogout, title, description, actions, children,
}: {
  product: string; subtitle: string; nav: NavItem[]; active: string; onNav: (id: string) => void
  user: string; onLogout: () => void; title: string; description?: string; actions?: ReactNode; children: ReactNode
}) {
  const [dark, setDark] = useState(() => localStorage.getItem('fits-theme') === 'dark')
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('fits-theme', dark ? 'dark' : 'light')
  }, [dark])
  return (
    <div className="dashboard-root flex min-h-screen bg-background text-foreground">
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-border bg-card md:flex">
        <div className="flex items-center gap-2.5 px-4 py-4">
          <div className="grid size-8 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">F</div>
          <div className="leading-tight">
            <div className="text-sm font-semibold">{product}</div>
            <div className="text-[11px] text-muted-foreground">{subtitle}</div>
          </div>
        </div>
        <nav className="flex flex-1 flex-col gap-0.5 px-2">
          {nav.map((n) => (
            <button key={n.id} onClick={() => onNav(n.id)}
              className={cn('flex h-8 items-center gap-2.5 rounded-md px-2.5 text-left text-[13px] [&_svg]:size-4',
                active === n.id ? 'bg-accent-50 font-medium text-accent-700' : 'text-muted-foreground hover:bg-accent')}>
              {n.icon}<span className="flex-1">{n.label}</span>
              {n.badge ? <span className="rounded bg-alert-strong px-1.5 text-[10px] font-semibold text-on-alert">{n.badge}</span> : null}
            </button>
          ))}
        </nav>
        <div className="flex items-center gap-2 border-t border-border px-3 py-3 text-xs">
          <div className="grid size-7 place-items-center rounded-full bg-muted font-semibold">{user.slice(0, 2).toUpperCase()}</div>
          <div className="flex-1 truncate">{user}</div>
          <button title="Theme" onClick={() => setDark(!dark)} className="rounded p-1 hover:bg-accent">{dark ? <Sun size={14} /> : <Moon size={14} />}</button>
          <button title="Sign out" onClick={onLogout} className="rounded p-1 hover:bg-accent"><LogOut size={14} /></button>
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <div className="flex gap-1 overflow-x-auto border-b border-border bg-card px-2 py-1.5 md:hidden">
          {nav.map((n) => (
            <button key={n.id} onClick={() => onNav(n.id)}
              className={cn('shrink-0 rounded-md px-2.5 py-1 text-xs', active === n.id ? 'bg-accent-50 font-medium text-accent-700' : 'text-muted-foreground')}>{n.label}</button>
          ))}
        </div>
        <header className="flex flex-wrap items-end justify-between gap-3 border-b border-border bg-card px-5 py-3">
          <div>
            <h1 className="text-lg font-semibold leading-tight">{title}</h1>
            {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
          </div>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
        <div className="space-y-4 p-4 md:p-5">{children}</div>
      </main>
    </div>
  )
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: string; tone?: 'alert' | 'good' }) {
  return (
    <div className="rounded-lg border border-border bg-card px-4 py-3">
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={cn('num mt-1 text-2xl font-semibold leading-none', tone === 'alert' && 'text-alert-strong', tone === 'good' && 'text-accent-700')}>{value}</div>
      {sub ? <div className="mt-1 text-[11px] text-muted-foreground">{sub}</div> : null}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-4 py-8 text-center text-sm text-muted-foreground">{children}</div>
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
      {label}{children}{hint ? <span className="font-normal text-subtle-foreground">{hint}</span> : null}
    </label>
  )
}

export function LoginCard({ product, onLogin, error }: { product: string; onLogin: (u: string, p: string) => void; error?: string }) {
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  return (
    <div className="dashboard-root grid min-h-screen place-items-center bg-background p-4">
      <form onSubmit={(e) => { e.preventDefault(); onLogin(u, p) }} className="w-full max-w-sm space-y-4 rounded-xl border border-border bg-card p-6">
        <div className="flex items-center gap-2.5">
          <div className="grid size-9 place-items-center rounded-lg bg-primary font-bold text-primary-foreground">F</div>
          <div><div className="font-semibold">{product}</div><div className="text-xs text-muted-foreground">FITS</div></div>
        </div>
        <Field label="User name"><input autoFocus value={u} onChange={(e) => setU(e.target.value)} className="h-9 rounded-lg border border-input bg-card px-3 text-sm text-foreground" /></Field>
        <Field label="Password"><input type="password" value={p} onChange={(e) => setP(e.target.value)} className="h-9 rounded-lg border border-input bg-card px-3 text-sm text-foreground" /></Field>
        {error ? <div className="rounded-md bg-alert-bg px-3 py-2 text-xs text-alert-strong">{error}</div> : null}
        <button className="h-9 w-full rounded-lg bg-primary text-sm font-medium text-primary-foreground">Sign in</button>
      </form>
    </div>
  )
}

export const when = (ms?: number | null) =>
  ms ? new Date(ms).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
