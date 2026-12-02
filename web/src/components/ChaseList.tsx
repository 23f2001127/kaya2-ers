import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { ChaseItem, IngestResult } from '../types/api'
import { useIngest } from '../lib/api'
import { fmtMoney, fmtPct, fmtPp, stageLabel } from '../lib/format'
import { ProvenancePopover } from './ProvenancePopover'
import { Badge } from './ui'

function AnswerBox({ call, vendorName }: { call: ChaseItem; vendorName: string }) {
  const { pid = '' } = useParams()
  const [text, setText] = useState('')
  const m = useIngest(pid)
  const res = m.data?.result as IngestResult | undefined
  return (
    <div className="mt-3 rounded-lg bg-surface-2 p-3">
      <label className="text-sm font-medium" htmlFor={`ans-${call.item_id}`}>Paste what {vendorName} said</label>
      <textarea id={`ans-${call.item_id}`} value={text} onChange={(e) => setText(e.target.value)} rows={3}
        placeholder={`e.g. "${call.item_id} will ship on 12 March 2027, factory test passed last week."`}
        className="mt-1 w-full rounded-md border border-line bg-surface p-2 text-sm" />
      <div className="mt-2 flex items-center gap-3">
        <button type="button" disabled={!text.trim() || m.isPending}
          onClick={() => m.mutate({ text, sender: `${call.vendor_id}@vendor.example`, subject: `Call notes: ${call.item_id}`, kind: 'CALL_TRANSCRIPT' })}
          className="rounded-md bg-[color:var(--ink)] px-3 py-1.5 text-sm font-medium text-[color:var(--surface)] disabled:opacity-50">
          {m.isPending ? 'Extracting and re-running…' : 'Add answer and re-run'}
        </button>
        {m.isError && <span className="text-sm text-risk">{(m.error as Error).message}</span>}
      </div>
      {res && (
        <div className="mt-3 text-sm">
          <strong>{res.new_events.length} commitment{res.new_events.length === 1 ? '' : 's'} found.</strong>{' '}
          P(on time) {fmtPct(res.p_on_time.before)} → {fmtPct(res.p_on_time.after)} ({fmtPp(res.p_on_time.after - res.p_on_time.before)}); expected delay cost{' '}
          {fmtMoney(res.expected_delay_cost.before)} → {fmtMoney(res.expected_delay_cost.after)}.
          {m.data?.needs_human && <div className="mt-1 text-warn">Needs a person: {m.data.human_reason}</div>}
        </div>
      )}
    </div>
  )
}

/** Today's calls, ranked by expected value of information (EVOI): what an answer is worth to the decision. */
export function ChaseList({ calls, vendorNames }: { calls: ChaseItem[]; vendorNames: Record<string, string> }) {
  const { pid } = useParams()
  const [open, setOpen] = useState<string | null>(null)
  if (calls.length === 0) return <p className="text-ink-2">No call is worth making today: no answer would change the plan.</p>
  return (
    <ol className="space-y-3">
      {calls.map((c, i) => {
        const key = `${c.vendor_id}:${c.item_id}`
        const name = vendorNames[c.vendor_id] ?? c.vendor_id
        return (
          <li key={key} className="rounded-xl border border-line bg-surface p-4">
            <div className="flex items-start gap-4">
              <span className="tnum mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface-2 font-semibold">{i + 1}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-lg font-semibold">Call {name}</span>
                  <span className="text-ink-2">about</span>
                  <Link to={`/p/${pid}/items/${c.item_id}`} className="font-medium text-accent hover:underline">{c.item_id}</Link>
                  {c.stage && <Badge>{stageLabel(c.stage)}</Badge>}
                </div>
                <p className="mt-1.5 text-[17px]">“{c.question}”</p>
                <p className="mt-1 text-sm text-ink-2">{c.why}</p>
              </div>
              <div className="shrink-0 text-right">
                <div className="flex items-center justify-end gap-1.5 text-sm text-ink-2">Worth <ProvenancePopover provs={c.provenance ?? []} label={`EVOI ${c.item_id}`} /></div>
                <div className="text-2xl font-semibold">{fmtMoney(c.evoi)}</div>
                <div className="tnum text-xs text-ink-3">95% CI {fmtMoney(c.evoi_ci95[0])} to {fmtMoney(c.evoi_ci95[1])}</div>
                <button type="button" onClick={() => setOpen(open === key ? null : key)}
                  className="mt-2 rounded-md border border-line px-3 py-1 text-sm font-medium hover:bg-surface-2">
                  {open === key ? 'Close' : 'Mark called'}
                </button>
              </div>
            </div>
            {open === key && <AnswerBox call={c} vendorName={name} />}
          </li>
        )
      })}
    </ol>
  )
}
