import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AuditTable } from '../components/AuditTable'
import { Badge, Card, ErrorBox, Loading } from '../components/ui'
import { useAudit, useResolve, useReviewTasks } from '../lib/api'
import { useApprover } from '../lib/approver'
import { fmtDate, labelCase } from '../lib/format'
import type { ReviewRow } from '../types/api'

function TaskCard({ t, resolver }: { t: ReviewRow; resolver: string }) {
  const { pid = '' } = useParams()
  const m = useResolve(pid)
  const [pick, setPick] = useState<string>('')
  const [note, setNote] = useState('')
  const open = t.status === 'OPEN'
  const ev = t.event
  return (
    <li className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={t.kind === 'CONFLICT' ? 'risk' : 'warn'}>{labelCase(t.kind)}</Badge>
        <span className="text-sm text-ink-2">{fmtDate(t.created_at)}{t.specialist ? ` · ${t.specialist}` : ''}</span>
        {!open && <Badge>{labelCase(t.status)}{t.resolution ? ` by ${t.resolution.resolver}` : ''}</Badge>}
      </div>
      <p className="mt-2">{t.reason}</p>
      {ev?.raw_quote && (
        <Link to={`/p/${pid}/documents/${ev.doc_id}?span=${ev.quote_span[0]}-${ev.quote_span[1]}`}
          className="mt-2 block rounded-md border-l-2 border-[color:var(--axis)] bg-surface-2 px-3 py-2 italic hover:border-[color:var(--series-1)]">“{ev.raw_quote}”</Link>
      )}
      {ev && (
        <p className="mt-1.5 text-sm text-ink-2">
          Read as: {ev.item_id ? <Link to={`/p/${pid}/items/${ev.item_id}`} className="font-medium text-accent hover:underline">{ev.item_id}</Link> : 'no item'}
          {' · '}{labelCase(ev.stage)}{ev.promised_date ? <> → <strong className="text-ink">{fmtDate(ev.promised_date)}</strong></> : ''}
          {ev.date_text ? <> (from “{ev.date_text}”)</> : ''}
        </p>
      )}
      {!ev && t.doc_id && <Link to={`/p/${pid}/documents/${t.doc_id}`} className="mt-2 inline-block text-sm text-accent hover:underline">Open {t.doc_id}</Link>}
      {open && (
        <div className="mt-3 space-y-2">
          {t.candidates && t.candidates.length > 0 && (
            <fieldset>
              <legend className="text-sm font-medium">Which item is it?</legend>
              <div className="mt-1 flex flex-wrap gap-2">
                {t.candidates.map((c) => (
                  <label key={c.item_id} className={`cursor-pointer rounded-md border px-3 py-1.5 text-sm ${pick === c.item_id ? 'border-[color:var(--series-1)] bg-[color:var(--series-1-wash)]' : 'border-line'}`}>
                    <input type="radio" name={`pick-${t.task_id}`} value={c.item_id} checked={pick === c.item_id} onChange={() => setPick(c.item_id)} className="sr-only" />
                    {c.item_id} <span className="text-ink-3">· match {(c.score * 100).toFixed(0)}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <div className="flex gap-2">
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (what you checked)" aria-label="Resolution note"
              className="flex-1 rounded-md border border-line bg-surface px-3 py-1.5 text-sm" />
            <button type="button" disabled={m.isPending || (!!t.candidates?.length && !pick)}
              onClick={() => m.mutate({ taskId: t.task_id, resolver, resolution: note || (pick ? `linked to ${pick}` : 'checked'), itemId: pick || null })}
              className="rounded-md bg-[color:var(--ink)] px-3 py-1.5 text-sm font-medium text-[color:var(--surface)] disabled:opacity-50">
              {t.candidates?.length ? 'Link and resolve' : 'Resolve'}
            </button>
            <button type="button" disabled={m.isPending} onClick={() => m.mutate({ taskId: t.task_id, resolver, resolution: note || 'dismissed', dismiss: true })}
              className="rounded-md border border-line px-3 py-1.5 text-sm font-medium disabled:opacity-50">Dismiss</button>
          </div>
          {m.isError && <p className="text-sm text-risk">{(m.error as Error).message}</p>}
        </div>
      )}
    </li>
  )
}

export function ReviewPage() {
  const { pid = '' } = useParams()
  const [status, setStatus] = useState<'OPEN' | 'ALL'>('OPEN')
  const [tab, setTab] = useState<'review' | 'audit'>('review')
  const tasks = useReviewTasks(pid, status)
  const audit = useAudit(pid)
  const [resolver, setResolver] = useApprover()
  const rows = tasks.data?.result ?? []
  const kinds = [...new Set(rows.map((r) => r.kind))]
  const [kind, setKind] = useState('')
  const shown = kind ? rows.filter((r) => r.kind === kind) : rows

  return (
    <div className="mx-auto max-w-[1300px] space-y-5">
      <div className="flex items-center gap-1 rounded-lg bg-surface-2 p-1 text-[15px] w-fit" role="tablist">
        {(['review', 'audit'] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} type="button" onClick={() => setTab(t)}
            className={`rounded-md px-4 py-1.5 ${tab === t ? 'bg-surface font-semibold shadow-sm' : 'text-ink-2'}`}>
            {t === 'review' ? 'Review queue' : 'Audit log'}
          </button>
        ))}
      </div>
      {tab === 'review' ? (
        <Card title="Needs a person" subtitle="Ambiguous links and dates, conflicting statements, low-confidence extractions and failures. Nothing here is guessed silently."
          right={
            <div className="flex items-center gap-3 text-sm">
              <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Task kind" className="rounded-md border border-line bg-surface px-2 py-1.5">
                <option value="">All kinds</option>
                {kinds.map((k) => <option key={k} value={k}>{labelCase(k)}</option>)}
              </select>
              <select value={status} onChange={(e) => setStatus(e.target.value as 'OPEN' | 'ALL')} aria-label="Status" className="rounded-md border border-line bg-surface px-2 py-1.5">
                <option value="OPEN">Open</option><option value="ALL">All</option>
              </select>
              <label className="text-ink-2">as <input value={resolver} onChange={(e) => setResolver(e.target.value)} className="ml-1 w-40 rounded-md border border-line bg-surface px-2 py-1 text-ink" /></label>
            </div>
          }>
          {tasks.isLoading ? <Loading /> : tasks.error ? <ErrorBox error={tasks.error} /> : shown.length === 0 ? <p className="text-ink-2">Nothing to review.</p> : (
            <ul className="space-y-3">{shown.slice(0, 60).map((t) => <TaskCard key={t.task_id} t={t} resolver={resolver} />)}</ul>
          )}
        </Card>
      ) : (
        <Card title="Audit log" subtitle="Every tool call (who, what, confidence, whether a human was needed, how many sources) and every human decision.">
          {audit.isLoading ? <Loading /> : audit.error ? <ErrorBox error={audit.error} /> : <AuditTable audit={audit.data!.result} />}
        </Card>
      )}
    </div>
  )
}
