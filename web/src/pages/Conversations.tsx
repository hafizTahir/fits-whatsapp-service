import { useEffect, useRef, useState } from 'react'
import { api } from '../http'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card } from '../ui/card'
import { Input } from '../ui/input'
import { Empty, when } from '../ui/shell'
import { cn } from '../ui/utils'

const TICK: Record<string, string> = { sent: '✓', delivered: '✓✓', read: '✓✓', failed: '!' }

export default function Conversations() {
  const [list, setList] = useState<any[]>([])
  const [q, setQ] = useState('')
  const [sel, setSel] = useState<string>('')
  const [thread, setThread] = useState<any>(null)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const load = () => api(`/admin/api/conversations?q=${encodeURIComponent(q)}`).then((d) => setList(d.conversations))
  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t) }, [q])
  const open = (id: string) => api(`/admin/api/conversations/${encodeURIComponent(id)}`).then(setThread)
  useEffect(() => { if (!sel) return; open(sel); const t = setInterval(() => open(sel), 6000); return () => clearInterval(t) }, [sel])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [thread?.messages?.length])
  const send = () => api(`/admin/api/conversations/${encodeURIComponent(sel)}/reply`, { json: { text } })
    .then(() => { setText(''); setErr(''); open(sel) }).catch((e) => setErr(e.message))
  return (
    <Card className="grid min-h-[70vh] grid-cols-1 overflow-hidden md:grid-cols-[320px_1fr]">
      <div className="border-b border-border md:border-b-0 md:border-r">
        <div className="p-3"><Input className="w-full" placeholder="Search number or name" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="max-h-[65vh] overflow-y-auto">
          {list.length ? list.map((c) => (
            <button key={c.id} onClick={() => setSel(c.id)} className={cn('flex w-full flex-col gap-0.5 border-t border-border px-3 py-2.5 text-left text-sm hover:bg-accent', sel === c.id && 'bg-accent-50')}>
              <div className="flex items-center gap-2"><span className="flex-1 truncate font-medium">{c.name || c.phone || c.id}</span>
                {c.unread ? <Badge tone="critical">{c.unread}</Badge> : null}<span className="text-[11px] text-muted-foreground">{when(c.last_ms)}</span></div>
              <div className="flex items-center gap-2 text-xs text-muted-foreground"><span className="flex-1 truncate" dir="auto">{c.last_direction === 'out' ? 'You: ' : ''}{c.last_body}</span>
                {c.owner ? <Badge>{c.owner}</Badge> : null}</div>
            </button>)) : <Empty>No conversations yet.</Empty>}
        </div>
      </div>
      <div className="flex flex-col">
        {thread ? <>
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <div><div className="font-semibold">{thread.contact.name || thread.contact.phone || thread.contact.id}</div>
              <div className="text-xs text-muted-foreground">{thread.contact.phone}{thread.contact.owner ? ` · with ${thread.contact.owner}` : ''}{thread.contact.opted_out ? ' · wrote STOP' : ''}</div></div>
            <Badge tone={thread.contact.window_open ? 'good' : 'neutral'}>{thread.contact.window_open ? 'window open' : 'window closed'}</Badge>
          </div>
          <div className="flex-1 space-y-2 overflow-y-auto bg-background p-4" style={{ maxHeight: '55vh' }}>
            {thread.messages.map((m: any) => (
              <div key={m.id} className={cn('max-w-[75%] rounded-lg px-3 py-2 text-sm', m.direction === 'in' ? 'bg-card border border-border' : 'ml-auto bg-accent-50')}>
                <div className="mb-0.5 text-[11px] text-muted-foreground">{m.direction === 'in' ? 'Customer' : m.app || 'Person'}{m.purpose && m.purpose !== 'manual' ? ` · ${m.purpose}` : ''}{m.ref ? ` · ${m.ref}` : ''}</div>
                <div className="whitespace-pre-line" dir="auto">{m.body}</div>
                <div className="mt-1 text-[11px] text-muted-foreground">{when(m.created_ms)}{m.direction === 'out' ? <span className={cn('ml-1.5', m.status === 'read' && 'text-chart-1', m.status === 'failed' && 'text-alert-strong')} title={m.error || m.status}>{TICK[m.status] || ''}</span> : null}</div>
                {m.error ? <div className="mt-1 text-[11px] text-alert-strong">{m.error}</div> : null}
              </div>))}
            <div ref={end} />
          </div>
          <div className="border-t border-border p-3">
            {thread.contact.window_open ? <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send() }}>
              <Input className="flex-1" dir="auto" placeholder="Reply as a person" value={text} onChange={(e) => setText(e.target.value)} /><Button>Send</Button></form>
              : <p className="text-xs text-muted-foreground">More than 24 hours since they last wrote: only a template can be sent now.</p>}
            {err ? <p className="mt-1 text-xs text-alert-strong">{err}</p> : null}
          </div>
        </> : <Empty>Select a conversation.</Empty>}
      </div>
    </Card>
  )
}
