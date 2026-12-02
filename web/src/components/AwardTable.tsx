import type { AwardView } from '../types/api'
import { fmtDate, fmtMoney, fmtPct, labelCase } from '../lib/format'
import { Badge, Legend, Td, Th } from './ui'

/** Bids compared on total risk-adjusted cost: price + expected delay cost (+ λ × tail). */
export function AwardTable({ award, vendorNames }: { award: AwardView; vendorNames: Record<string, string> }) {
  const bids = Object.fromEntries(award.bids.map((b) => [b.bid_id, b]))
  const rows = [...award.ranking].sort((a, b) => a.trc - b.trc)
  const max = Math.max(...rows.map((r) => r.price + r.exp_delay_cost))
  return (
    <div className="space-y-6">
      <table className="w-full border-collapse text-[15px]">
        <thead>
          <tr><Th>Bidder</Th><Th>Quote</Th><Th right>Price</Th><Th right>Expected delay cost</Th><Th right>Tail (CVaR90)</Th><Th right>Total risk-adjusted</Th><Th right>P(best)</Th><Th right>P(on time)</Th></tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const b = bids[r.bid_id]
            const best = r.bid_id === award.recommended_bid_id
            return (
              <tr key={r.bid_id} className={best ? 'bg-[color:var(--series-1-wash)]' : ''}>
                <Td>
                  <div className="flex items-center gap-2 font-medium">{vendorNames[r.vendor_id] ?? r.vendor_id}{best && <Badge tone="good">Recommended</Badge>}</div>
                  {r.vendor_label && <div className="text-xs text-ink-2">track record: {labelCase(r.vendor_label)}</div>}
                </Td>
                <Td>{b?.quoted_date ? fmtDate(b.quoted_date) : b?.quoted_lead_time_days ? `${b.quoted_lead_time_days} days` : '—'}</Td>
                <Td right>{fmtMoney(r.price)}</Td>
                <Td right className="text-risk">{fmtMoney(r.exp_delay_cost)}</Td>
                <Td right>{fmtMoney(r.cvar90)}</Td>
                <Td right className="font-semibold">{fmtMoney(r.trc)}</Td>
                <Td right>{fmtPct(r.p_best)}</Td>
                <Td right>{r.p_on_time != null ? fmtPct(r.p_on_time) : '—'}</Td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <div>
        <Legend items={[{ label: 'Price', color: 'var(--series-1)' }, { label: 'Expected delay cost', color: 'var(--risk)' }]} />
        <div className="mt-3 space-y-2">
          {rows.map((r) => (
            <div key={r.bid_id} className="grid grid-cols-[200px_1fr_90px] items-center gap-3 text-sm">
              <span className="truncate">{vendorNames[r.vendor_id] ?? r.vendor_id}</span>
              <div className="flex h-5 gap-[2px]">
                <div className="h-full rounded-l" style={{ width: `${(r.price / max) * 100}%`, background: 'var(--series-1)' }} title={`Price ${fmtMoney(r.price)}`} />
                <div className="h-full rounded-r" style={{ width: `${(r.exp_delay_cost / max) * 100}%`, background: 'var(--risk)' }} title={`Expected delay cost ${fmtMoney(r.exp_delay_cost)}`} />
              </div>
              <span className="tnum text-right font-medium">{fmtMoney(r.price + r.exp_delay_cost)}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
