import { Link, useParams } from 'react-router-dom'
import type { PlannedAction } from '../types/api'
import { useApprove } from '../lib/api'
import { fmtDays, fmtMoney, labelCase } from '../lib/format'
import { ProvenancePopover } from './ProvenancePopover'
import { Badge, Td, Th } from './ui'

export function ApproveButton({ action, approver }: { action: PlannedAction; approver: string }) {
  const { pid = '' } = useParams()
  const m = useApprove(pid)
  if (!action.approval_id) return <span className="text-sm text-ink-3">no approval needed</span>
  if (action.approval_status && action.approval_status !== 'PENDING_APPROVAL') {
    return <Badge tone={action.approval_status === 'COMMITTED' ? 'good' : 'neutral'}>{labelCase(action.approval_status)}</Badge>
  }
  const go = (decision: 'APPROVE' | 'REJECT') => m.mutate({ approvalId: action.approval_id!, approver, decision })
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <button type="button" disabled={m.isPending} onClick={() => go('APPROVE')}
          className="rounded-md bg-[color:var(--ink)] px-3 py-1.5 text-sm font-medium text-[color:var(--surface)] disabled:opacity-50">
          {m.isPending ? 'Re-simulating…' : 'Approve'}
        </button>
        <button type="button" disabled={m.isPending} onClick={() => go('REJECT')}
          className="rounded-md border border-line px-3 py-1.5 text-sm font-medium disabled:opacity-50">Reject</button>
      </div>
      {m.isError && <span className="max-w-56 text-right text-xs text-risk">{(m.error as Error).message}</span>}
    </div>
  )
}

export function PlanTable({ actions, approver }: { actions: PlannedAction[]; approver: string }) {
  const { pid } = useParams()
  if (actions.length === 0) {
    return <p className="text-ink-2">No action in the catalog beats doing nothing at this budget. That is a valid answer, not a failure.</p>
  }
  return (
    <table className="w-full border-collapse text-[15px]">
      <thead>
        <tr><Th>Action</Th><Th>Item</Th><Th right>Cost</Th><Th right>Days gained (P50)</Th><Th right>Cuts expected delay cost by</Th><Th right>Decision</Th></tr>
      </thead>
      <tbody>
        {actions.map((a) => (
          <tr key={a.action_id}>
            <Td>
              <div className="flex items-center gap-2 font-medium">{labelCase(a.kind ?? 'action')} <ProvenancePopover provs={a.provenance ?? []} label={a.action_id} /></div>
              <div className="mt-0.5 max-w-xl text-sm text-ink-2">{a.description ?? a.rationale}</div>
              {a.description && <div className="mt-1 max-w-xl text-xs text-ink-3">{a.rationale}</div>}
            </Td>
            <Td>{a.item_id ? <Link className="text-accent hover:underline" to={`/p/${pid}/items/${a.item_id}`}>{a.item_id}</Link> : 'campus-wide'}</Td>
            <Td right>{fmtMoney(a.cost)}</Td>
            <Td right>{fmtDays(a.days_gained_p50)}</Td>
            <Td right className="font-medium text-good">{fmtMoney(a.marginal_benefit)}</Td>
            <Td right><ApproveButton action={a} approver={approver} /></Td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
