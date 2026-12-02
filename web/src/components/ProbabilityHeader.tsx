import { Link, useParams } from 'react-router-dom'
import { FIXTURES, useRisk, useStatus } from '../lib/api'
import { daysBetween, fmtDate, fmtMoney, fmtPct } from '../lib/format'
import { ProvenancePopover } from './ProvenancePopover'

/** The always-visible line: probability, range and dollars, never just a status colour. */
export function ProbabilityHeader() {
  const { pid = '' } = useParams()
  const s = useStatus(pid)
  const r = useRisk(pid)
  const st = s.data?.result
  const risk = r.data?.result.risk
  const slip = risk ? daysBetween(risk.target, risk.quantile_dates.p80) : null
  return (
    <header className="flex flex-wrap items-center gap-x-8 gap-y-2 border-b border-line bg-surface px-8 py-3">
      <div className="min-w-0">
        <div className="truncate text-lg font-semibold">{st?.project.name ?? pid}</div>
        <div className="text-sm text-ink-2">
          as of {fmtDate(st?.as_of)} · target {fmtDate(st?.project.target_energization)}{FIXTURES && ' · offline snapshot'}
        </div>
      </div>
      {risk && (
        <div className="flex items-center gap-8">
          <div>
            <div className="flex items-center gap-1.5 text-xs uppercase tracking-wide text-ink-3">
              P(energize on time) <ProvenancePopover provs={r.data!.provenance} confidence={r.data!.confidence.score} label="P(on time)" />
            </div>
            <div className={`tnum text-2xl font-semibold ${risk.p_on_time < 0.5 ? 'text-risk' : ''}`}>{fmtPct(risk.p_on_time)}</div>
          </div>
          <div>
            <div className="text-xs uppercase tracking-wide text-ink-3">P50 – P80 date</div>
            <div className="tnum text-lg font-medium">{fmtDate(risk.quantile_dates.p50)} – {fmtDate(risk.quantile_dates.p80)}</div>
            {slip != null && <div className="text-xs text-ink-2">{slip > 0 ? `P80 is ${slip} days after target` : `P80 is ${-slip} days before target`}</div>}
          </div>
          <div>
            <div className="text-xs uppercase tracking-wide text-ink-3">Expected delay cost</div>
            <div className="tnum text-lg font-medium">{fmtMoney(risk.expected_delay_cost)}</div>
          </div>
        </div>
      )}
      {st && (
        <div className="ml-auto flex gap-3 text-sm">
          <Link to={`/p/${pid}/recovery`} className="rounded-md bg-surface-2 px-3 py-1.5 hover:bg-[color:var(--grid)]">
            <span className="tnum font-semibold">{st.pending_approvals}</span> awaiting approval
          </Link>
          <Link to={`/p/${pid}/review`} className="rounded-md bg-surface-2 px-3 py-1.5 hover:bg-[color:var(--grid)]">
            <span className="tnum font-semibold">{st.open_review_tasks}</span> to review
          </Link>
        </div>
      )}
    </header>
  )
}
