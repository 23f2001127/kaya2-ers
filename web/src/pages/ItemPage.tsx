import { Link, useParams } from 'react-router-dom'
import { EvidenceViewer } from '../components/EvidenceViewer'
import { PromiseDriftChart } from '../components/PromiseDriftChart'
import { ProvenancePopover } from '../components/ProvenancePopover'
import { StageGanttWithBands } from '../components/StageGanttWithBands'
import { Badge, Card, ErrorBox, Loading, Stat } from '../components/ui'
import { useItem, useStatus } from '../lib/api'
import { fmtDate, fmtMoney, fmtPct, labelCase } from '../lib/format'
import type { Envelope } from '../types/api'
import type { DriverBreakdown } from '../types/schema'

function Drivers({ drivers }: { drivers: Envelope<DriverBreakdown> }) {
  const d = drivers.result
  const max = Math.max(...d.effects.map((e) => Math.abs(Math.log(e.multiplier))), 0.05)
  return (
    <div>
      <div className="flex items-center gap-2 text-sm text-ink-2">
        Baseline {labelCase(d.stage ?? 'FABRICATION')} for this category: <strong className="text-ink">{Math.round(d.baseline_days)} days</strong>
        <ProvenancePopover provs={drivers.provenance} confidence={drivers.confidence.score} label="forecast drivers" />
      </div>
      <ul className="mt-3 space-y-2">
        {d.effects.map((e) => {
          const w = (Math.abs(Math.log(e.multiplier)) / max) * 50
          const up = e.multiplier >= 1
          return (
            <li key={e.feature} className="grid grid-cols-[180px_1fr_70px] items-center gap-3 text-sm" title={e.note}>
              <span className="truncate">{labelCase(e.feature)}</span>
              <div className="relative h-4">
                <div className="absolute inset-y-0 left-1/2 w-px bg-[color:var(--axis)]" />
                <div className="absolute top-0.5 h-3 rounded" style={{
                  left: up ? '50%' : `${50 - w}%`, width: `${Math.max(w, 0.5)}%`, background: up ? 'var(--risk)' : 'var(--series-1)',
                }} />
              </div>
              <span className="tnum text-right">×{e.multiplier.toFixed(2)}</span>
            </li>
          )
        })}
      </ul>
      <p className="mt-2 text-xs text-ink-3">Multipliers on duration; left of centre shortens, right lengthens.</p>
    </div>
  )
}

export function ItemPage() {
  const { pid = '', itemId = '' } = useParams()
  const q = useItem(pid, itemId)
  const s = useStatus(pid)
  if (q.isLoading) return <Loading what={`Loading ${itemId}`} />
  if (q.error) return <ErrorBox error={q.error} />
  const env = q.data!
  const d = env.result
  const asOf = s.data?.result.as_of ?? env.as_of
  const r = d.risk
  const drivers = d.drivers && 'result' in d.drivers ? d.drivers : null

  return (
    <div className="mx-auto max-w-[1500px] space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <Link to={`/p/${pid}/risk-owners`} className="text-sm text-accent hover:underline">← Risk owners</Link>
          <h1 className="mt-1 text-2xl font-semibold">{d.item.item_id} <span className="font-normal text-ink-2">· {d.item.description}</span></h1>
          <div className="mt-1 flex items-center gap-2 text-sm text-ink-2">
            <Badge>{labelCase(d.item.category)}</Badge>
            {d.vendor ? <span>{d.vendor.display_name}</span> : <Badge tone="warn">not yet awarded</Badge>}
            {d.item.po_id && <span>· PO {d.item.po_id}{d.item.po_line ? `/${d.item.po_line}` : ''}</span>}
          </div>
        </div>
      </div>

      {r && (
        <Card>
          <div className="grid grid-cols-5 gap-8">
            <Stat label="Share of expected delay cost" value={fmtMoney(r.shapley_cost)} tone={r.shapley_cost > 0 ? 'risk' : 'neutral'}
              sub={`95% CI ${fmtMoney(r.shapley_ci95[0])} to ${fmtMoney(r.shapley_ci95[1])}`} provs={r.provenance ?? []} confidence={env.confidence.score} />
            <Stat label="On critical path" value={fmtPct(r.criticality_index)} sub="share of simulated futures" provs={r.provenance ?? []} />
            <Stat label="P(late vs need date)" value={fmtPct(r.p_late_vs_roj)} tone={r.p_late_vs_roj >= 0.5 ? 'risk' : 'neutral'} sub={`needed ${fmtDate(d.item.roj_date)}`} provs={r.provenance ?? []} />
            <Stat label="Expected on site (P50)" value={fmtDate(r.expected_arrival)} provs={env.provenance} confidence={env.confidence.score} />
            <Stat label="Belief confidence" value={fmtPct(d.belief?.confidence)} sub={`${d.promises.length} vendor statement${d.promises.length === 1 ? '' : 's'}`} provs={env.provenance} />
          </div>
        </Card>
      )}

      <Card title="Stages" subtitle="Completed stages at their actual dates; open stages with the simulated P10–P90 finish window.">
        <StageGanttWithBands detail={d} asOf={asOf} />
      </Card>

      <div className="grid grid-cols-[3fr_2fr] gap-6">
        <Card title="Promise drift" subtitle="Each dot is a promise: when it was made (x) and the date promised (y). Click a dot to read the source.">
          <PromiseDriftChart detail={d} asOf={asOf} />
        </Card>
        <Card title="What drives the lead-time forecast">
          {drivers ? <Drivers drivers={drivers} /> : <p className="text-ink-2">No forecast drivers for this item.</p>}
          {(d.chases.length > 0 || d.actions.length > 0) && (
            <div className="mt-5 border-t border-line pt-4 text-sm">
              {d.chases.map((c) => <p key={c.question} className="mb-2"><Badge tone="warn">Call today</Badge> “{c.question}” (worth {fmtMoney(c.evoi)})</p>)}
              {d.actions.length > 0 && <p className="text-ink-2">{d.actions.length} catalog offer{d.actions.length === 1 ? '' : 's'}: {d.actions.map((a) => `${labelCase(a.kind)} ${fmtMoney(a.cost)}`).join(' · ')}</p>}
            </div>
          )}
        </Card>
      </div>

      <Card title="Evidence" subtitle="Every vendor statement about this item, with the verified quote. Click to open the document at that span.">
        <EvidenceViewer promises={d.promises} />
      </Card>
    </div>
  )
}
