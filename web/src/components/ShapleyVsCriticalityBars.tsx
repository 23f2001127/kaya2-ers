import { useNavigate, useParams } from 'react-router-dom'
import type { ItemRow } from '../types/api'
import { fmtMoney, fmtPct } from '../lib/format'
import { ProvenancePopover } from './ProvenancePopover'

/**
 * Two aligned bar columns per item: who owns the expected delay cost (Shapley, with its 95% CI) and how often the
 * item is on the critical path. The contrast is the point: frequently critical is not the same as costly.
 */
export function ShapleyVsCriticalityBars({ rows, limit = 14 }: { rows: ItemRow[]; limit?: number }) {
  const nav = useNavigate()
  const { pid } = useParams()
  const material = rows.filter((r) => r.risk && (Math.abs(r.risk.shapley_cost) >= 1000 || r.risk.criticality_index >= 0.005))
  const shown = material.slice(0, limit)
  const hidden = rows.filter((r) => r.risk).length - shown.length
  const maxPhi = Math.max(1, ...shown.map((r) => Math.max(r.risk!.shapley_ci95[1], r.risk!.shapley_cost)))
  const minPhi = Math.min(0, ...shown.map((r) => r.risk!.shapley_ci95[0]))
  const span = maxPhi - minPhi
  const x = (v: number) => ((v - minPhi) / span) * 100

  return (
    <div role="table" aria-label="Risk owners: Shapley expected delay cost and criticality" className="w-full">
      <div role="row" className="grid grid-cols-[220px_1fr_1fr] gap-6 border-b border-line pb-2 text-xs font-medium uppercase tracking-wide text-ink-3">
        <span role="columnheader">Item</span>
        <span role="columnheader">Share of expected delay cost (Shapley, 95% CI)</span>
        <span role="columnheader">On the critical path (criticality index)</span>
      </div>
      {shown.map((r) => {
        const k = r.risk!
        return (
          <div role="row" key={r.item_id}
            className="group grid cursor-pointer grid-cols-[220px_1fr_1fr] items-center gap-6 border-b border-line py-2.5 hover:bg-surface-2"
            onClick={() => nav(`/p/${pid}/items/${r.item_id}`)}>
            <div role="cell" className="min-w-0">
              <div className="truncate font-medium text-ink group-hover:text-accent">{r.item_id}</div>
              <div className="truncate text-xs text-ink-2">{r.category.toLowerCase().replace(/_/g, ' ')} · {r.vendor_name ?? 'not yet awarded'}</div>
            </div>
            <div role="cell" className="flex items-center gap-3">
              <div className="relative h-5 flex-1" title={`${fmtMoney(k.shapley_cost)} (95% CI ${fmtMoney(k.shapley_ci95[0])} to ${fmtMoney(k.shapley_ci95[1])})`}>
                {minPhi < 0 && <div className="absolute inset-y-0 w-px bg-[color:var(--axis)]" style={{ left: `${x(0)}%` }} />}
                <div className="absolute top-0.5 h-4 rounded-r" style={{
                  left: `${x(Math.min(0, k.shapley_cost))}%`,
                  width: `${Math.max(0.4, Math.abs(x(k.shapley_cost) - x(0)))}%`,
                  background: 'var(--risk)',
                }} />
                <div className="absolute top-1/2 h-px bg-[color:var(--ink)]" style={{ left: `${x(k.shapley_ci95[0])}%`, width: `${x(k.shapley_ci95[1]) - x(k.shapley_ci95[0])}%` }} />
                <div className="absolute top-1 h-3 w-px bg-[color:var(--ink)]" style={{ left: `${x(k.shapley_ci95[0])}%` }} />
                <div className="absolute top-1 h-3 w-px bg-[color:var(--ink)]" style={{ left: `${x(k.shapley_ci95[1])}%` }} />
              </div>
              <span className="tnum w-20 text-right text-sm font-medium">{fmtMoney(k.shapley_cost)}</span>
              <span onClick={(e) => e.stopPropagation()}><ProvenancePopover provs={k.provenance ?? []} label={r.item_id} /></span>
            </div>
            <div role="cell" className="flex items-center gap-3">
              <div className="relative h-5 flex-1">
                <div className="absolute top-0.5 h-4 rounded-r" style={{ width: `${Math.max(0.4, k.criticality_index * 100)}%`, background: 'var(--series-1)' }} />
              </div>
              <span className="tnum w-14 text-right text-sm font-medium">{fmtPct(k.criticality_index)}</span>
            </div>
          </div>
        )
      })}
      {hidden > 0 && (
        <p className="pt-3 text-sm text-ink-2">
          {hidden} other item{hidden === 1 ? '' : 's'} carry no measurable delay cost and are rarely critical today (see the table below).
        </p>
      )}
    </div>
  )
}
