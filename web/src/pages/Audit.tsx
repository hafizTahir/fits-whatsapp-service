import { useEffect, useState } from 'react'
import { api } from '../http'
import { Card, CardContent } from '../ui/card'
import { Empty, when } from '../ui/shell'
import { Table, TBody, TD, TH, THead, TR } from '../ui/table'

export default function Audit() {
  const [rows, setRows] = useState<any[]>([])
  useEffect(() => { api('/admin/api/audit').then((d) => setRows(d.entries)) }, [])
  return (
    <Card><CardContent className="pt-4">{rows.length ? <Table><THead><TR><TH>When</TH><TH>Who</TH><TH>What</TH><TH>Detail</TH></TR></THead>
      <TBody>{rows.map((a, i) => <TR key={i}><TD>{when(a.at_ms)}</TD><TD>{a.actor}</TD><TD>{a.action}</TD><TD className="text-xs text-muted-foreground">{a.detail}</TD></TR>)}</TBody></Table>
      : <Empty>Nothing yet.</Empty>}</CardContent></Card>
  )
}
