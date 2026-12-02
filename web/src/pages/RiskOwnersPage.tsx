import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ShapleyVsCriticalityBars } from '../components/ShapleyVsCriticalityBars'
import { Card, ErrorBox, Loading, Td, Th } from '../components/ui'
import { useItems } from '../lib/api'
import { fmtDate, fmtMoney, fmtPct, labelCase } from '../lib/format'

export function RiskOwnersPage() {
  const { pid = '' } = useParams()
  const items = useItems(pid)
  const [filter, setFilter] = useState('')
  const rows = useMemo(() => {
    const all = items.data?.result ?? []
    const f = filter.trim().toLowerCase()
    return f ? all.filter((r) => `${r.item_id} ${r.category} ${r.vendor_name ?? ''}`.toLowerCase().includes(f)) : all
  }, [items.data, filter])
  if (items.isLoading) return <Loading />
  if (items.error) return <ErrorBox error={items.error} />

  return (
    <div className="mx-auto max-w-[1500px] space-y-6">
      <Card title="Risk owners: cost share vs critical-path frequency"
        subtitle="Shapley splits the expected delay cost fairly among items (with a 95% interval). Criticality only counts how often an item is on the critical path. They disagree on purpose: an item can be critical often but cheap, or rarely critical but expensive when it is. Click a row for the item.">
        <ShapleyVsCriticalityBars rows={rows} />
      </Card>
      <Card title={`All items (${rows.length})`} right={
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by item, category or vendor" aria-label="Filter items"
          className="w-80 rounded-md border border-line bg-surface px-3 py-1.5 text-sm" />}>
        <div className="max-h-[640px] overflow-auto">
          <table className="w-full border-collapse text-[15px]">
            <thead className="sticky top-0 bg-surface">
              <tr><Th>Item</Th><Th>Category</Th><Th>Vendor</Th><Th right>Shapley cost</Th><Th right>Criticality</Th><Th right>Cruciality</Th><Th right>P(late vs need date)</Th><Th right>Expected on site</Th><Th right>Need date</Th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.item_id} className="hover:bg-surface-2">
                  <Td><Link className="font-medium text-accent hover:underline" to={`/p/${pid}/items/${r.item_id}`}>{r.item_id}</Link></Td>
                  <Td>{labelCase(r.category)}</Td>
                  <Td>{r.vendor_name ?? <span className="text-ink-3">not awarded</span>}</Td>
                  <Td right>{fmtMoney(r.risk?.shapley_cost)}</Td>
                  <Td right>{fmtPct(r.risk?.criticality_index)}</Td>
                  <Td right>{r.risk ? r.risk.cruciality.toFixed(2) : '—'}</Td>
                  <Td right className={(r.risk?.p_late_vs_roj ?? 0) >= 0.5 ? 'text-risk' : ''}>{fmtPct(r.risk?.p_late_vs_roj)}</Td>
                  <Td right>{fmtDate(r.risk?.expected_arrival)}</Td>
                  <Td right>{fmtDate(r.roj_date)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
