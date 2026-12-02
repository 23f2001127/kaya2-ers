import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { EnergizationHistogram } from '../components/EnergizationHistogram'
import { TimelineSlider } from '../components/TimelineSlider'
import { Card, ErrorBox, HumanFlag, Loading, Stat } from '../components/ui'
import { useRisk, useTimeline } from '../lib/api'
import { daysBetween, fmtDate, fmtMoney, fmtPct, fmtPp } from '../lib/format'

export function EnergizationPage() {
  const { pid = '' } = useParams()
  const [mode, setMode] = useState<'copula' | 'independent'>('copula')
  const live = useRisk(pid, 'copula')
  const indep = useRisk(pid, 'independent')
  const tl = useTimeline(pid)
  const points = tl.data?.result ?? []
  // the selected day resets whenever the project or the number of stored days changes
  const key = `${pid}:${points.length}`
  const [sel, setSel] = useState<{ key: string; i: number } | null>(null)
  const idx = sel?.key === key ? sel.i : null
  const setIdx = (i: number) => setSel({ key, i })

  if (live.isLoading) return <Loading what="Simulating energization" />
  if (live.error) return <ErrorBox error={live.error} />

  const atLatest = idx == null || idx === points.length - 1
  const view = mode === 'independent' && atLatest ? indep.data : live.data
  const env = view ?? live.data!
  const risk = env.result.risk
  const dist = env.result.distribution
  const pt = !atLatest ? points[idx!] : null
  const p = pt ? pt.p_on_time : risk.p_on_time
  const q = pt ? pt.quantile_dates : risk.quantile_dates
  const el = pt ? pt.expected_delay_cost : risk.expected_delay_cost
  const cvar = pt ? pt.cvar90_delay_cost : risk.cvar90_delay_cost
  const bins = pt ? pt.bins ?? [] : dist?.bins ?? []
  const asOf = pt ? pt.as_of : env.result.as_of
  const mcse = risk.mc_standard_errors ?? {}
  const indepP = indep.data?.result.risk.p_on_time
  const slip80 = daysBetween(risk.target, q.p80)

  return (
    <div className="mx-auto max-w-[1500px] space-y-6">
      <HumanFlag reason={live.data!.needs_human ? live.data!.human_reason : null} />
      <Card>
        <div className="grid grid-cols-5 gap-8">
          <Stat big label="P(energize by target)" value={fmtPct(p)} tone={p < 0.5 ? 'risk' : 'good'}
            sub={<>target {fmtDate(risk.target)}{!pt && mcse.p_on_time != null && <> · ±{fmtPct(1.96 * mcse.p_on_time, 1)} sim. error</>}</>}
            provs={env.provenance} confidence={env.confidence.score} />
          <Stat label="Median date (P50)" value={fmtDate(q.p50)} sub={`${daysBetween(risk.target, q.p50)} days vs target`} provs={env.provenance} />
          <Stat label="P80 date" value={fmtDate(q.p80)} sub={slip80 > 0 ? `${slip80} days late in 1 of 5 worlds` : 'inside the target'} provs={env.provenance} />
          <Stat label="Expected delay cost" value={fmtMoney(el)}
            sub={!pt && mcse.expected_delay_cost != null ? `±${fmtMoney(1.96 * mcse.expected_delay_cost)} sim. error` : 'mean over scenarios'}
            provs={env.provenance} tone={el > 0 ? 'risk' : 'neutral'} />
          <Stat label="Worst-10% average (CVaR90)" value={fmtMoney(cvar)} sub="mean cost in the worst tenth" provs={env.provenance} />
        </div>
      </Card>

      <Card title="When will the campus energize?"
        subtitle={`${(env.result.risk.n_scenarios).toLocaleString()} simulated futures as of ${fmtDate(asOf)}${pt ? ' (stored run)' : ''}. Each bar is the share of futures energizing in that window.`}
        right={
          <div className="flex items-center gap-1 rounded-lg bg-surface-2 p-1 text-sm" role="group" aria-label="Correlation model">
            {(['copula', 'independent'] as const).map((m) => (
              <button key={m} type="button" disabled={!atLatest} onClick={() => setMode(m)} aria-pressed={mode === m}
                className={`rounded-md px-3 py-1.5 ${mode === m ? 'bg-surface font-semibold shadow-sm' : 'text-ink-2'} disabled:opacity-40`}>
                {m === 'copula' ? 'Correlated shocks' : 'Independent'}
              </button>
            ))}
          </div>
        }>
        {bins.length > 0 ? <EnergizationHistogram bins={bins} target={risk.target} p50={q.p50} p80={q.p80} /> : <p className="text-ink-2">No distribution stored for this run.</p>}
        {indepP != null && atLatest && (
          <p className="mt-3 text-sm text-ink-2">
            Treating every item as independent gives P(on time) {fmtPct(indepP)} vs {fmtPct(live.data!.result.risk.p_on_time)} with shared factory, commodity and
            logistics shocks ({fmtPp(indepP - live.data!.result.risk.p_on_time)}).{' '}
            {Math.abs(indepP - live.data!.result.risk.p_on_time) < 0.02
              ? 'Here the gap is small: one dominant item drives the risk, so shared shocks matter little today.'
              : indepP > live.data!.result.risk.p_on_time
                ? 'Ignoring shared shocks would overstate the chance of hitting the target.'
                : 'Here shared shocks help: correlated items tend to be early together as well as late together.'}
          </p>
        )}
      </Card>

      <Card title="How the forecast moved" subtitle="Scrub through simulated days to watch the distribution react as vendor emails and milestones arrive.">
        {tl.isLoading ? <Loading /> : <TimelineSlider points={points} index={idx ?? points.length - 1} onChange={setIdx} />}
      </Card>

      <Card title="Who owns the risk" subtitle="Top items by share of expected delay cost (Shapley). Full breakdown on Risk owners."
        right={<Link to={`/p/${pid}/risk-owners`} className="text-sm text-accent hover:underline">All items →</Link>}>
        <ul className="grid grid-cols-3 gap-4">
          {risk.item_risk.slice(0, 3).map((r) => (
            <li key={r.item_id}>
              <Link to={`/p/${pid}/items/${r.item_id}`} className="block rounded-lg border border-line p-4 hover:bg-surface-2">
                <div className="font-semibold">{r.item_id}</div>
                <div className="mt-1 text-2xl font-semibold text-risk">{fmtMoney(r.shapley_cost)}</div>
                <div className="text-sm text-ink-2">critical in {fmtPct(r.criticality_index)} of futures · late vs need-date {fmtPct(r.p_late_vs_roj)}</div>
                <div className="mt-1 text-xs text-ink-3">expected on site {fmtDate(r.expected_arrival)}</div>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
