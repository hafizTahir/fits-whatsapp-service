import { useEffect, useState } from 'react'
import { api } from '../http'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader } from '../ui/card'
import { Input } from '../ui/input'
import { Field, when } from '../ui/shell'
import { Table, TBody, TD, TH, THead, TR } from '../ui/table'

type AppRow = { id?: number; name: string; display_name: string; callback_url: string; keywords: string; is_default: boolean; active: boolean; key_prefix?: string; created_ms?: number }
const blank: AppRow = { name: '', display_name: '', callback_url: '', keywords: '', is_default: false, active: true }

export default function Apps() {
  const [apps, setApps] = useState<AppRow[]>([])
  const [edit, setEdit] = useState<AppRow | null>(null)
  const [secret, setSecret] = useState<{ api_key: string; signing_secret: string } | null>(null)
  const [err, setErr] = useState('')
  const load = () => api('/admin/api/apps').then((d) => setApps(d.apps))
  useEffect(() => { load() }, [])
  const save = () => {
    if (!edit) return
    const req = edit.id ? api(`/admin/api/apps/${edit.id}`, { method: 'PUT', json: edit }) : api('/admin/api/apps', { json: edit })
    req.then((d: any) => { if (d.api_key) setSecret(d); setEdit(null); setErr(''); load() }).catch((e) => setErr(e.message))
  }
  const rotate = (a: AppRow) => { if (confirm(`New keys for ${a.name}? The old ones stop working at once.`)) api(`/admin/api/apps/${a.id}/rotate`, { json: {} }).then(setSecret) }
  return (
    <>
      {secret ? <Card className="border-accent-700"><CardContent className="space-y-2 pt-4 text-sm">
        <p className="font-medium">Copy these into the app's settings now. They are not shown again.</p>
        <div className="font-mono text-xs">WHATSAPP_SERVICE_KEY={secret.api_key}</div>
        <div className="font-mono text-xs">WHATSAPP_SERVICE_SIGNING_SECRET={secret.signing_secret}</div>
        <Button size="sm" variant="outline" onClick={() => setSecret(null)}>Done</Button></CardContent></Card> : null}
      <Card>
        <CardHeader title="Apps" description="Each FITS module gets its own key. Incoming messages go to the app whose keyword they start with, else the app that owns the chat, else the default app."
          action={<Button size="sm" onClick={() => setEdit({ ...blank })}>Add app</Button>} />
        <CardContent><Table><THead><TR><TH>App</TH><TH>Keywords</TH><TH>Callback URL</TH><TH>Key</TH><TH>Status</TH><TH /></TR></THead>
          <TBody>{apps.map((a) => <TR key={a.id}>
            <TD><div className="font-medium">{a.name}</div><div className="text-xs text-muted-foreground">{a.display_name} · {when(a.created_ms)}</div></TD>
            <TD dir="auto">{a.keywords || '-'}{a.is_default ? <Badge className="ml-1" tone="good">default</Badge> : null}</TD>
            <TD className="max-w-64 truncate text-xs">{a.callback_url || '-'}</TD><TD className="font-mono text-xs">{a.key_prefix}…</TD>
            <TD><Badge tone={a.active ? 'good' : 'neutral'}>{a.active ? 'on' : 'off'}</Badge></TD>
            <TD className="text-right"><Button size="sm" variant="ghost" onClick={() => setEdit(a)}>Edit</Button><Button size="sm" variant="ghost" onClick={() => rotate(a)}>New keys</Button></TD>
          </TR>)}</TBody></Table></CardContent>
      </Card>
      {edit ? <Card><CardHeader title={edit.id ? `Edit ${edit.name}` : 'New app'} /><CardContent className="grid gap-3 md:grid-cols-2">
        <Field label="Name" hint="lowercase, e.g. qms"><Input disabled={!!edit.id} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Display name"><Input value={edit.display_name} onChange={(e) => setEdit({ ...edit, display_name: e.target.value })} /></Field>
        <Field label="Callback URL" hint="where incoming messages and statuses are sent"><Input value={edit.callback_url} onChange={(e) => setEdit({ ...edit, callback_url: e.target.value })} /></Field>
        <Field label="Keywords" hint="comma-separated, e.g. queue, طابور"><Input dir="auto" value={edit.keywords} onChange={(e) => setEdit({ ...edit, keywords: e.target.value })} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_default} onChange={(e) => setEdit({ ...edit, is_default: e.target.checked })} />Default app (gets messages no other app claims)</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} />Switched on</label>
        <div className="flex gap-2 md:col-span-2"><Button onClick={save}>Save</Button><Button variant="outline" onClick={() => setEdit(null)}>Cancel</Button>
          {err ? <span className="self-center text-xs text-alert-strong">{err}</span> : null}</div>
      </CardContent></Card> : null}
    </>
  )
}
