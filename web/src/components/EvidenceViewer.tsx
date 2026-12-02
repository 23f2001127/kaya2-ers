import { Link, useParams } from 'react-router-dom'
import type { ItemDetail } from '../types/api'
import { fmtDate, fmtPct, labelCase, stageLabel } from '../lib/format'
import { Badge } from './ui'

/** Every commitment we hold for the item, newest first, each linked to its exact source span. */
export function EvidenceViewer({ promises }: { promises: ItemDetail['promises'] }) {
  const { pid } = useParams()
  if (promises.length === 0) return <p className="text-ink-2">No vendor statements mention this item yet.</p>
  return (
    <ul className="divide-y divide-[color:var(--border)]">
      {[...promises].reverse().map((p) => (
        <li key={p.event_id} className="py-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{fmtDate(p.stated_at)}</span>
            <Badge>{stageLabel(p.stage)}</Badge>
            {p.promised_date ? <span>→ promised <strong>{fmtDate(p.promised_date)}</strong></span> : <span className="text-ink-2">{labelCase(p.event_type)}</span>}
            {p.flags.map((f) => <Badge key={f} tone={f === 'RETRACTION' ? 'risk' : 'warn'}>{labelCase(f)}</Badge>)}
            <span className="ml-auto text-xs text-ink-3">extraction confidence {fmtPct(p.confidence.score)}</span>
          </div>
          <Link to={`/p/${pid}/documents/${p.doc_id}?span=${p.quote_span[0]}-${p.quote_span[1]}`}
            className="mt-1.5 block rounded-md border-l-2 border-[color:var(--axis)] bg-surface-2 px-3 py-2 italic hover:border-[color:var(--series-1)]">
            “{p.raw_quote}”
          </Link>
          <div className="mt-1 text-xs text-ink-3">
            {p.doc_id} · chars {p.quote_span[0]}–{p.quote_span[1]}{p.doc_sender ? ` · from ${p.doc_sender}` : ''}{p.doc_subject ? ` · “${p.doc_subject}”` : ''}
          </div>
        </li>
      ))}
    </ul>
  )
}
