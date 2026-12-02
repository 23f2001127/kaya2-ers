import { Area, AreaChart, ReferenceLine, ResponsiveContainer, XAxis } from 'recharts'
import type { VendorRow } from '../types/api'
import { fmtMoney, fmtPct, labelCase } from '../lib/format'
import { ProvenancePopover } from './ProvenancePopover'
import { Badge, Meter } from './ui'

const LABEL_TONE: Record<string, 'risk' | 'good' | 'warn' | 'neutral'> = {
  OPTIMISTIC: 'risk', RELIABLE: 'good', PADDED: 'warn', UNCERTAIN: 'warn', INSUFFICIENT_DATA: 'neutral',
}

/** One vendor: integrity score, label, posterior of its schedule bias, revision behaviour, exposure. */
export function VendorCard({ row, domain }: { row: VendorRow; domain: [number, number] }) {
  const r = row.reliability
  const m = r.momentum ?? {}
  return (
    <article className="flex flex-col rounded-xl border border-line bg-surface p-5">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate text-lg font-semibold">{row.vendor.display_name}</h3>
          <div className="text-sm text-ink-2">{row.vendor.vendor_id} · {row.items.length} item{row.items.length === 1 ? '' : 's'} here</div>
        </div>
        <Badge tone={LABEL_TONE[r.label] ?? 'neutral'}>{labelCase(r.label)}</Badge>
      </header>

      <div className="mt-4 grid grid-cols-2 gap-4">
        <div>
          <div className="flex items-center gap-1.5 text-sm text-ink-2">Integrity score <ProvenancePopover provs={row.provenance} confidence={row.confidence} label={row.vendor.display_name} /></div>
          <div className="mt-0.5 text-2xl font-semibold">{fmtPct(r.pis)}</div>
          <div className="mt-1.5"><Meter value={r.pis} label="Promise integrity score" /></div>
        </div>
        <div>
          <div className="text-sm text-ink-2">Risk it carries here</div>
          <div className={`mt-0.5 text-2xl font-semibold ${row.exposure > 0 ? 'text-risk' : ''}`}>{fmtMoney(row.exposure)}</div>
          <div className="mt-1 text-xs text-ink-3">sum of its items' Shapley cost</div>
        </div>
      </div>

      <div className="mt-4">
        <div className="flex items-baseline justify-between text-sm">
          <span className="text-ink-2">Schedule bias (posterior)</span>
          <span className="tnum">{r.bias_mean >= 0 ? '+' : ''}{r.bias_mean.toFixed(2)} <span className="text-ink-3">[{r.bias_ci90[0].toFixed(2)}, {r.bias_ci90[1].toFixed(2)}] 90%</span></span>
        </div>
        <div className="h-[72px]">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={row.density} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
              <XAxis dataKey="x" type="number" domain={domain} allowDataOverflow hide />
              <Area dataKey="density" type="monotone" stroke={r.bias_mean > 0.05 ? 'var(--risk)' : 'var(--series-1)'} strokeWidth={2}
                fill={r.bias_mean > 0.05 ? 'var(--risk-wash)' : 'var(--series-1-wash)'} isAnimationActive={false} />
              <ReferenceLine x={0} stroke="var(--ink)" strokeWidth={1} label={{ value: 'honest', position: 'insideTopRight', fill: 'var(--ink-2)', fontSize: 11 }} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
        <div className="flex justify-between text-xs text-ink-3"><span>← pads its dates</span><span>same scale on every card</span><span>over-promises →</span></div>
      </div>

      <dl className="mt-4 grid grid-cols-3 gap-2 text-sm">
        <div><dt className="text-ink-3">Observations</dt><dd className="tnum font-medium">{r.n_obs}</dd></div>
        <div><dt className="text-ink-3">Revisions</dt><dd className="tnum font-medium">{m.n_revisions ?? 0}</dd></div>
        <div><dt className="text-ink-3">Slip after slip</dt><dd className="tnum font-medium">{m.p_slip_after_slip != null ? fmtPct(m.p_slip_after_slip) : '—'}</dd></div>
      </dl>
      <p className="mt-4 border-t border-line pt-3 text-sm leading-relaxed text-ink">{r.summary}</p>
    </article>
  )
}
