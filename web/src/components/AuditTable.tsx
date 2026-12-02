import { useState } from 'react'
import type { AuditView } from '../types/api'
import { fmtPct } from '../lib/format'
import { Badge, Td, Th } from './ui'

function when(ts: string) {
  return ts.replace('T', ' ').slice(0, 19)
}

export function AuditTable({ audit }: { audit: AuditView }) {
  const [tool, setTool] = useState('')
  const [caller, setCaller] = useState('')
  const tools = [...new Set(audit.tool_calls.map((c) => `${c.specialist} · ${c.tool}`))].sort()
  const callers = [...new Set(audit.tool_calls.map((c) => c.caller ?? '—'))].sort()
  const rows = audit.tool_calls.filter((c) => (!tool || `${c.specialist} · ${c.tool}` === tool) && (!caller || (c.caller ?? '—') === caller))
  return (
    <div className="space-y-6">
      {(audit.approvals.length > 0 || audit.review_resolutions.length > 0) && (
        <div>
          <h3 className="mb-2 font-semibold">Human decisions</h3>
          <table className="w-full border-collapse text-sm">
            <thead><tr><Th>When</Th><Th>Who</Th><Th>Decision</Th><Th>On</Th></tr></thead>
            <tbody>
              {audit.approvals.map((a) => (
                <tr key={a.idempotency_key}><Td className="tnum">{when(a.ts)}</Td><Td>{a.approver}</Td>
                  <Td><Badge tone={a.decision === 'APPROVE' ? 'good' : 'neutral'}>{a.decision.toLowerCase()}</Badge></Td><Td className="font-mono text-xs">{a.action_id}</Td></tr>
              ))}
              {audit.review_resolutions.map((r) => (
                <tr key={r.task_id}><Td>—</Td><Td>{r.resolver}</Td><Td>{r.resolution}{r.item_id ? ` → ${r.item_id}` : ''}</Td><Td className="font-mono text-xs">{r.task_id}</Td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          <h3 className="font-semibold">Tool calls (newest first) <span className="font-normal text-ink-3">· {rows.length} shown</span></h3>
          <div className="flex gap-2 text-sm">
            <select value={caller} onChange={(e) => setCaller(e.target.value)} aria-label="Caller" className="rounded-md border border-line bg-surface px-2 py-1.5">
              <option value="">All callers</option>{callers.map((c) => <option key={c}>{c}</option>)}
            </select>
            <select value={tool} onChange={(e) => setTool(e.target.value)} aria-label="Tool" className="rounded-md border border-line bg-surface px-2 py-1.5">
              <option value="">All tools</option>{tools.map((t) => <option key={t}>{t}</option>)}
            </select>
          </div>
        </div>
        <div className="max-h-[560px] overflow-auto">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 bg-surface"><tr><Th>Time (UTC)</Th><Th>Caller</Th><Th>Specialist · tool</Th><Th right>Confidence</Th><Th>Needs human</Th><Th right>Sources</Th><Th right>ms</Th><Th>Model</Th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={c.error ? 'bg-risk-wash' : ''}>
                  <Td className="tnum whitespace-nowrap">{when(c.ts)}</Td>
                  <Td>{c.caller ?? '—'}</Td>
                  <Td><span className="text-ink-2">{c.specialist}</span> · <span className="font-medium">{c.tool}</span>{c.error && <div className="text-xs text-risk">{c.error.slice(0, 160)}</div>}</Td>
                  <Td right>{c.confidence != null ? fmtPct(c.confidence) : '—'}</Td>
                  <Td>{c.needs_human ? <Badge tone="warn">yes</Badge> : <span className="text-ink-3">no</span>}</Td>
                  <Td right>{c.provenance_count ?? '—'}</Td>
                  <Td right>{c.timing_ms ?? '—'}</Td>
                  <Td className="text-xs text-ink-2">{c.llm_model ?? 'local maths'}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
