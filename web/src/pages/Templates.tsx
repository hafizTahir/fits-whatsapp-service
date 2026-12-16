import { useEffect, useState } from 'react'
import { api } from '../http'
import { Badge } from '../ui/badge'
import { Card, CardContent, CardHeader } from '../ui/card'
import { Empty } from '../ui/shell'
import { Table, TBody, TD, TH, THead, TR } from '../ui/table'

const TONE: Record<string, 'good' | 'warning' | 'critical'> = { APPROVED: 'good', PENDING: 'warning', REJECTED: 'critical' }

export default function Templates() {
  const [rows, setRows] = useState<any[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api('/admin/api/templates').then((d) => setRows(d.templates)).catch((e) => setErr(e.message)) }, [])
  return (
    <Card>
      <CardHeader title="Templates at Meta" description="Apps submit their own templates through the API (POST /v1/templates)." />
      <CardContent>{err ? <p className="text-sm text-alert-strong">{err}</p> : !rows ? <p className="text-sm text-muted-foreground">Asking Meta...</p> : rows.length ?
        <Table><THead><TR><TH>Name</TH><TH>Language</TH><TH>Category</TH><TH>Status</TH></TR></THead>
          <TBody>{rows.map((t, i) => <TR key={i}><TD className="font-medium">{t.name}</TD><TD>{t.language}</TD><TD>{t.category}</TD>
            <TD><Badge tone={TONE[t.status]}>{String(t.status).toLowerCase()}</Badge>{t.rejected_reason && t.rejected_reason !== 'NONE' ? <span className="ml-2 text-xs text-muted-foreground">{t.rejected_reason}</span> : null}</TD></TR>)}</TBody></Table>
        : <Empty>No templates yet.</Empty>}</CardContent>
    </Card>
  )
}
