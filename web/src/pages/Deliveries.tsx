import { useEffect, useState } from 'react'
import { api } from '../http'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader } from '../ui/card'
import { Select } from '../ui/input'
import { Empty, when } from '../ui/shell'
import { Table, TBody, TD, TH, THead, TR } from '../ui/table'

const TONE: Record<string, 'good' | 'warning' | 'critical'> = { delivered: 'good', pending: 'warning', failed: 'critical' }

export default function Deliveries() {
  const [rows, setRows] = useState<any[]>([])
  const [status, setStatus] = useState('')
  const load = () => api(`/admin/api/deliveries?status=${status}`).then((d) => setRows(d.deliveries))
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t) }, [status])
  return (
    <Card>
      <CardHeader title="Forwarded to apps" description="Retried 5 s, 20 s, 80 s ... until the app answers; then failed (retry here)."
        action={<Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option><option value="pending">Pending</option><option value="failed">Failed</option><option value="delivered">Delivered</option></Select>} />
      <CardContent>{rows.length ? <Table><THead><TR><TH>When</TH><TH>App</TH><TH>Event</TH><TH>Attempts</TH><TH>Status</TH><TH>Last error</TH><TH /></TR></THead>
        <TBody>{rows.map((d) => <TR key={d.id}><TD>{when(d.created_ms)}</TD><TD className="font-medium">{d.app}</TD><TD>{d.event}</TD><TD>{d.attempts}</TD>
          <TD><Badge tone={TONE[d.status]}>{d.status}</Badge></TD><TD className="text-xs text-muted-foreground">{d.last_error}</TD>
          <TD>{d.status === 'failed' ? <Button size="sm" variant="outline" onClick={() => api(`/admin/api/deliveries/${d.id}/retry`, { json: {} }).then(load)}>Retry</Button> : null}</TD></TR>)}</TBody></Table>
        : <Empty>Nothing forwarded yet.</Empty>}</CardContent>
    </Card>
  )
}
