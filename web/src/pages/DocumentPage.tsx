import { useEffect, useRef } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Badge, Card, ErrorBox, Loading } from '../components/ui'
import { useDocument } from '../lib/api'
import { fmtDate, labelCase, stageLabel } from '../lib/format'

/** The source document with every extracted quote highlighted; ?span=a-b scrolls to and emphasizes one. */
export function DocumentPage() {
  const { pid = '', docId = '' } = useParams()
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const q = useDocument(pid, docId)
  const active = sp.get('span')
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    ref.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [q.data, active])
  if (q.isLoading) return <Loading what={`Opening ${docId}`} />
  if (q.error) return <ErrorBox error={q.error} />
  const { document: doc, highlights, status } = q.data!.result
  const text = doc.text
  const parts: React.ReactNode[] = []
  let at = 0
  const spans = [...highlights].sort((a, b) => a.start - b.start).filter((h, i, arr) => i === 0 || h.start >= arr[i - 1].end)
  for (const h of spans) {
    if (h.start > at) parts.push(text.slice(at, h.start))
    const isActive = active === `${h.start}-${h.end}`
    parts.push(
      <mark key={h.event_id} ref={isActive ? ref : undefined} className={`evidence ${isActive ? 'active' : ''}`}
        title={`${h.item_id ?? 'unlinked'} · ${stageLabel(h.stage)}${h.promised_date ? ` → ${fmtDate(h.promised_date)}` : ''}`}>
        {text.slice(h.start, h.end)}
      </mark>,
    )
    at = h.end
  }
  parts.push(text.slice(at))

  return (
    <div className="mx-auto max-w-[1300px] space-y-5">
      <button type="button" onClick={() => nav(-1)} className="text-sm text-accent hover:underline">← Back</button>
      <div className="grid grid-cols-[2fr_1fr] gap-6">
        <Card title={doc.subject ?? doc.doc_id} subtitle={`${labelCase(doc.kind)} · ${doc.sender ?? 'unknown sender'} · received ${fmtDate(doc.received_at)} · ${doc.doc_id}`}>
          <pre className="whitespace-pre-wrap font-sans text-[17px] leading-relaxed">{parts}</pre>
        </Card>
        <Card title={`Extracted (${highlights.length})`} subtitle={`Status: ${labelCase(status ?? 'unknown')}. Each quote was verified against the text before use.`}>
          <ul className="space-y-3">
            {highlights.map((h) => (
              <li key={h.event_id} className={`rounded-md p-2 text-sm ${active === `${h.start}-${h.end}` ? 'bg-[rgba(244,166,0,0.18)]' : 'bg-surface-2'}`}>
                <div className="flex flex-wrap items-center gap-2">
                  {h.item_id ? <Link to={`/p/${pid}/items/${h.item_id}`} className="font-medium text-accent hover:underline">{h.item_id}</Link> : <Badge tone="warn">unlinked</Badge>}
                  <Badge>{stageLabel(h.stage)}</Badge>
                  {h.flags.map((f) => <Badge key={f} tone="warn">{labelCase(f)}</Badge>)}
                </div>
                <div className="mt-1">{h.promised_date ? <>promised <strong>{fmtDate(h.promised_date)}</strong></> : labelCase(h.event_type)} · chars {h.start}–{h.end}</div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  )
}
