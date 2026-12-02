import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { AwardTable } from '../components/AwardTable'
import { ProvenancePopover } from '../components/ProvenancePopover'
import { Card, ErrorBox, HumanFlag, Loading } from '../components/ui'
import { FIXTURES, useAward, useVendors } from '../lib/api'
import { fmtDate } from '../lib/format'

const FIXTURE_LAMBDAS = [0, 0.5, 1]

export function AwardPage() {
  const { pid = '' } = useParams()
  const [lambda, setLambda] = useState(0)
  const q = useAward(pid, lambda)
  const v = useVendors(pid)
  const names = Object.fromEntries((v.data?.result ?? []).map((r) => [r.vendor.vendor_id, r.vendor.display_name]))
  if (q.isLoading && !q.data) return <Loading what="Comparing bids" />
  if (q.error && !q.data) return <ErrorBox error={q.error} />
  const env = q.data!
  const a = env.result
  const pkg = a.package as { package_id?: string; award_date?: string; items?: string[] }

  return (
    <div className="mx-auto max-w-[1400px] space-y-6">
      <HumanFlag reason={env.needs_human ? env.human_reason : null} />
      <Card title={<span className="flex items-center gap-2">Which bid to award{pkg.package_id ? `: ${pkg.package_id}` : ''} <ProvenancePopover provs={env.provenance} confidence={env.confidence.score} label="award" /></span>}
        subtitle={`Each quote is corrected for the bidder's track record, then simulated in the project schedule${pkg.award_date ? ` (award ${fmtDate(pkg.award_date)})` : ''}. The cheapest price is not always the cheapest outcome.`}
        right={
          <div className="w-80">
            <label htmlFor="lambda" className="flex justify-between text-sm text-ink-2">
              <span>Risk aversion λ (weight on the worst 10%)</span><span className="tnum font-semibold text-ink">{lambda.toFixed(2)}</span>
            </label>
            {FIXTURES ? (
              <div className="mt-1 flex gap-1">
                {FIXTURE_LAMBDAS.map((l) => <button key={l} type="button" onClick={() => setLambda(l)} aria-pressed={l === lambda}
                  className={`flex-1 rounded-md px-2 py-1 text-sm ${l === lambda ? 'bg-surface-2 font-semibold' : 'border border-line'}`}>{l}</button>)}
              </div>
            ) : (
              <input id="lambda" type="range" min={0} max={2} step={0.25} value={lambda} onChange={(e) => setLambda(Number(e.target.value))} className="mt-1 w-full" />
            )}
          </div>
        }>
        <AwardTable award={a} vendorNames={names} />
      </Card>
      <Card title="Why">
        <ul className="list-disc space-y-1.5 pl-5">
          {a.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
        {q.isFetching && <p className="mt-2 text-sm text-ink-3">Re-simulating…</p>}
      </Card>
    </div>
  )
}
