import { useEffect, useState } from 'react'
import { api } from '../http'
import { Card, CardContent, CardHeader } from '../ui/card'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Input } from '../ui/input'
import { Stat } from '../ui/shell'
import { Table, TBody, TD, TH, THead, TR } from '../ui/table'

export default function Overview() {
  const [d, setD] = useState<any>(null)
  const [to, setTo] = useState('')
  const [msg, setMsg] = useState('')
  useEffect(() => { api('/admin/api/overview').then(setD).catch((e) => setMsg(e.message)) }, [])
  if (!d) return <p className="text-sm text-muted-foreground">{msg || 'Loading...'}</p>
  const c = d.counts, con = d.connection, n = con.number || {}
  const webhook = location.origin + con.webhook_path
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Messages in" value={c.in_24h} sub="last 24 hours" />
        <Stat label="Messages out" value={c.out_24h} sub={`${c.failed_24h} failed`} tone={c.failed_24h ? 'alert' : undefined} />
        <Stat label="Open windows" value={c.open_windows} sub="can be answered freely (24 h)" />
        <Stat label="Deliveries" value={c.deliveries_pending} sub={`${c.deliveries_failed} failed`} tone={c.deliveries_failed ? 'alert' : undefined} />
      </div>
      <Card>
        <CardHeader title={n.verified_name || 'Connection to Meta'} description="WhatsApp Cloud API"
          action={<Badge tone={con.sending && con.receiving ? 'good' : 'warning'}>{con.sending && con.receiving ? 'Connected' : con.sending ? 'Sending only' : 'Not set up'}</Badge>} />
        <CardContent className="space-y-3 text-sm">
          {con.number_error ? <div className="rounded-md bg-alert-bg px-3 py-2 text-xs text-alert-strong">{con.number_error}</div> : null}
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[['Number', n.display_phone_number], ['Quality', n.quality_rating], ['API version', con.graph_version], ['Webhook URL', webhook]].map(([k, v]) => (
              <div key={k}><dt className="text-[11px] uppercase text-muted-foreground">{k}</dt><dd className="break-all font-medium">{v || '-'}</dd></div>))}
          </dl>
          {con.missing.length ? <p className="text-xs text-muted-foreground">Missing settings in .env: <b>{con.missing.join(', ')}</b></p> : null}
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setMsg('')
            api('/admin/api/test', { json: { to } }).then(() => setMsg("Sent Meta's hello_world template. Check the phone.")).catch((er) => setMsg(er.message)) }}>
            <Input placeholder="Mobile for a test message" value={to} onChange={(e) => setTo(e.target.value)} />
            <Button variant="outline" disabled={!con.sending}>Send test</Button>
            {msg ? <span className="text-xs text-muted-foreground">{msg}</span> : null}
          </form>
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="By app" description="Last 24 hours" />
        <CardContent><Table><THead><TR><TH>App</TH><TH>In</TH><TH>Out</TH></TR></THead>
          <TBody>{d.per_app.map((a: any) => <TR key={a.app}><TD className="font-medium">{a.app}</TD><TD>{a.in_24h}</TD><TD>{a.out_24h}</TD></TR>)}</TBody></Table></CardContent>
      </Card>
    </>
  )
}
