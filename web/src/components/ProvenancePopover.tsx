import { useEffect, useId, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { Provenance } from '../types/api'
import { fmtPct } from '../lib/format'

const KIND: Record<string, string> = {
  DOCUMENT: 'Document',
  RECORDING: 'Recording',
  DATASET_ROW: 'Dataset',
  BENCHMARK: 'Benchmark',
  WEBSITE: 'Website',
  MODEL: 'Model run',
  INPUT: 'Input',
  HUMAN: 'Person',
}

function spanOf(locator?: string | null): string | null {
  const m = locator?.match(/chars?\s+(\d+)\s*[-–]\s*(\d+)/)
  return m ? `${m[1]}-${m[2]}` : null
}

/** The source icon on every number: click to see where it came from. */
export function ProvenancePopover({ provs, confidence, label }: { provs: Provenance[]; confidence?: number; label?: string }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLSpanElement>(null)
  const id = useId()
  const { pid = '' } = useParams()

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])

  return (
    <span ref={ref} className="relative inline-flex">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}
        title={`Sources${label ? ` for ${label}` : ''}`}
        className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-line text-[11px] font-semibold text-ink-3 hover:border-[color:var(--series-1)] hover:text-accent">
        <span aria-hidden>i</span>
        <span className="sr-only">Show sources</span>
      </button>
      {open && (
        <div id={id} role="dialog" aria-label={`Sources${label ? ` for ${label}` : ''}`}
          className="absolute left-0 top-6 z-50 w-[440px] max-w-[80vw] rounded-lg border border-line bg-surface p-3 text-left text-sm font-normal text-ink shadow-xl">
          <div className="mb-2 flex items-baseline justify-between gap-3">
            <strong>Sources{label ? ` · ${label}` : ''}</strong>
            {confidence != null && <span className="text-xs text-ink-2">confidence {fmtPct(confidence)}</span>}
          </div>
          {provs.length === 0 && <p className="text-ink-2">No sources recorded.</p>}
          <ul className="max-h-80 space-y-2 overflow-auto">
            {provs.map((p, i) => {
              const span = spanOf(p.locator)
              return (
                <li key={i} className="rounded-md bg-surface-2 p-2">
                  <div className="flex items-center gap-2 text-xs text-ink-2">
                    <span className="rounded bg-surface px-1.5 py-0.5 font-medium text-ink">{KIND[p.source_type] ?? p.source_type}</span>
                    {p.source_type === 'DOCUMENT' ? (
                      <Link className="font-mono text-accent underline-offset-2 hover:underline"
                        to={`/p/${pid}/documents/${p.ref}${span ? `?span=${span}` : ''}`}>{p.ref}</Link>
                    ) : (
                      <span className="break-all font-mono">{p.ref}</span>
                    )}
                    {p.locator && <span>· {p.locator}</span>}
                  </div>
                  {p.quote && <blockquote className="mt-1 border-l-2 border-[color:var(--axis)] pl-2 italic">“{p.quote}”</blockquote>}
                  {p.note && <p className="mt-1 text-ink-2">{p.note}</p>}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </span>
  )
}
