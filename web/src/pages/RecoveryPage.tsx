import { useParams } from 'react-router-dom'
import { PlanTable } from '../components/PlanTable'
import { Badge, Card, ErrorBox, HumanFlag, Loading, Stat, Td, Th } from '../components/ui'
import { FIXTURES, usePlan, useStatus } from '../lib/api'
import { useApprover } from '../lib/approver'
import { fmtMoney, fmtPct, fmtPp, labelCase } from '../lib/format'

export function RecoveryPage() {
  const { pid = '' } = useParams()
  const q = usePlan(pid)
  const s = useStatus(pid)
  const [approver, setApprover] = useApprover()
  if (q.isLoading) return <Loading what="Loading the plan" />
  if (q.error) return <ErrorBox error={q.error} />
  const env = q.data!
  const v = env.result
  const plan = v.plan
  const budget = s.data?.result.project.recovery_budget

  return (
    <div className="mx-auto max-w-[1500px] space-y-6">
      <HumanFlag reason={env.needs_human ? env.human_reason : null} />
      {plan && (
        <Card title="Recommended recovery plan"
          subtitle={`Chosen from ${v.catalog_size} priced offers in the catalog (never invented). Optimized on shared scenarios, then re-checked on ${plan.oos_scenarios.toLocaleString()} fresh ones.`}>
          <div className="grid grid-cols-5 gap-8">
            <Stat label="P(on time): now → with plan" value={<>{fmtPct(plan.p_on_time_before)} → <span className="text-good">{fmtPct(plan.p_on_time_after)}</span></>}
              sub={fmtPp(plan.p_on_time_after - plan.p_on_time_before)} provs={env.provenance} confidence={env.confidence.score} />
            <Stat label="Expected delay cost" value={<>{fmtMoney(plan.expected_cost_before)} → {fmtMoney(plan.expected_cost_after)}</>}
              sub={`saves ${fmtMoney(plan.expected_cost_before - plan.expected_cost_after)} net of spend`} provs={env.provenance} />
            <Stat label="Spend" value={fmtMoney(plan.total_cost)} sub={budget != null ? `budget ${fmtMoney(budget)}` : undefined} provs={env.provenance} />
            <Stat label="P(beats the runner-up)" value={fmtPct(plan.p_beats_runner_up)}
              sub={plan.runner_up.length ? `runner-up: ${plan.runner_up.join(', ')}` : 'runner-up: do nothing'} provs={env.provenance} />
            <Stat label="Solver" value={<span className="text-xl">{plan.solver === 'milp_saa' ? 'MILP (SAA)' : labelCase(plan.solver)}</span>}
              sub={`${plan.solver_status}${plan.greedy_action_ids.length ? ` · greedy picked ${plan.greedy_action_ids.length}` : ''}`} />
          </div>
        </Card>
      )}

      <Card title="Actions awaiting a decision" subtitle="Spending needs a named person. Approving commits the action and re-runs the simulation, so the numbers above update."
        right={
          <label className="text-sm text-ink-2">Approving as{' '}
            <input value={approver} onChange={(e) => setApprover(e.target.value)} className="ml-1 w-48 rounded-md border border-line bg-surface px-2 py-1 text-ink" />
          </label>
        }>
        {FIXTURES && <p className="mb-3 text-sm text-ink-3">Offline snapshot: approvals are disabled.</p>}
        {plan ? <PlanTable actions={plan.chosen} approver={approver} /> : <p className="text-ink-2">No plan in the latest run.</p>}
      </Card>

      {(v.committed.length > 0 || v.decisions.length > 0) && (
        <Card title="Committed actions and decisions">
          <table className="w-full border-collapse text-[15px]">
            <thead><tr><Th>Action</Th><Th>Item</Th><Th right>Cost</Th><Th>Status</Th></tr></thead>
            <tbody>
              {v.committed.map(({ action: a }) => (
                <tr key={a.action_id}><Td>{a.description ?? labelCase(a.kind)}</Td><Td>{a.item_id ?? 'campus-wide'}</Td><Td right>{fmtMoney(a.cost)}</Td><Td><Badge tone="good">Committed</Badge></Td></tr>
              ))}
              {v.decisions.filter((d) => d.decision === 'REJECT').map((d) => (
                <tr key={d.idempotency_key}><Td>{d.action_id}</Td><Td>—</Td><Td right>—</Td><Td><Badge>Rejected by {d.approver}</Badge></Td></tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
