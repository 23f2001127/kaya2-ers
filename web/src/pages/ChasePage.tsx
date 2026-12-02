import { Link, useParams } from 'react-router-dom'
import { ChaseList } from '../components/ChaseList'
import { Card, ErrorBox, Loading, Td, Th } from '../components/ui'
import { useChases, useVendors } from '../lib/api'
import { fmtMoney, fmtPct } from '../lib/format'

export function ChasePage() {
  const { pid = '' } = useParams()
  const q = useChases(pid)
  const v = useVendors(pid)
  if (q.isLoading) return <Loading what="Ranking calls" />
  if (q.error) return <ErrorBox error={q.error} />
  const c = q.data!.result
  const names = Object.fromEntries((v.data?.result ?? []).map((r) => [r.vendor.vendor_id, r.vendor.display_name]))
  return (
    <div className="mx-auto max-w-[1300px] space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Who to call today</h1>
        <p className="mt-1 max-w-3xl text-ink-2">
          Ranked by expected value of information: how much an honest answer would improve the recovery decision, in dollars. After the call, paste the answer and the plan re-runs.
        </p>
      </div>
      <ChaseList calls={c.calls} vendorNames={names} />
      {c.late_not_worth_calling.length > 0 && (
        <Card title="Not worth a call today" subtitle={`Answers here would not change any decision (expected value below ${fmtMoney(c.min_evoi)}), even where the item looks late.`}>
          <table className="w-full border-collapse text-[15px]">
            <thead><tr><Th>Item</Th><Th right>P(late vs need date)</Th><Th right>Value of an answer</Th><Th right>Criticality</Th><Th right>Shapley cost</Th><Th>Why not</Th></tr></thead>
            <tbody>
              {c.late_not_worth_calling.map((r) => (
                <tr key={r.item_id}>
                  <Td className="whitespace-nowrap"><Link to={`/p/${pid}/items/${r.item_id}`} className="font-medium text-accent hover:underline">{r.item_id}</Link></Td>
                  <Td right>{r.p_late_vs_roj != null ? fmtPct(r.p_late_vs_roj) : '—'}</Td><Td right>{r.evoi != null ? fmtMoney(r.evoi) : '≈ $0'}</Td><Td right>{fmtPct(r.criticality)}</Td><Td right>{fmtMoney(r.shapley_cost)}</Td>
                  <Td className="text-sm text-ink-2">{r.why}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
