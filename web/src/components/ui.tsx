import type { ReactNode } from 'react'
import type { Provenance } from '../types/api'
import { ProvenancePopover } from './ProvenancePopover'

export function Card({ title, subtitle, right, children, className = '' }: {
  title?: ReactNode
  subtitle?: ReactNode
  right?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-5 ${className}`}>
      {(title || right) && (
        <header className="mb-4 flex items-start justify-between gap-4">
          <div>
            {title && <h2 className="text-lg font-semibold leading-tight">{title}</h2>}
            {subtitle && <p className="mt-1 text-sm text-ink-2">{subtitle}</p>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

/** A number with its range and its sources. */
export function Stat({ label, value, sub, provs, confidence, tone = 'neutral', big = false }: {
  label: string
  value: ReactNode
  sub?: ReactNode
  provs?: Provenance[]
  confidence?: number
  tone?: 'neutral' | 'risk' | 'good'
  big?: boolean
}) {
  const color = tone === 'risk' ? 'text-risk' : tone === 'good' ? 'text-good' : 'text-ink'
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-1.5 text-sm text-ink-2">
        <span>{label}</span>
        {provs && <ProvenancePopover provs={provs} confidence={confidence} label={label} />}
      </div>
      <div className={`${big ? 'text-[44px]' : 'text-[28px]'} mt-0.5 font-semibold leading-none tracking-tight ${color}`}>
        {value}
      </div>
      {sub && <div className="mt-1.5 text-sm text-ink-2">{sub}</div>}
    </div>
  )
}

const BADGE: Record<string, string> = {
  risk: 'bg-risk-wash text-risk',
  good: 'bg-[color:var(--series-1-wash)] text-ink',
  warn: 'bg-[rgba(244,166,0,0.18)] text-ink',
  neutral: 'bg-surface-2 text-ink-2',
}

export function Badge({ children, tone = 'neutral', title }: { children: ReactNode; tone?: keyof typeof BADGE; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-medium ${BADGE[tone]}`}>
      {children}
    </span>
  )
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <div className="p-8 text-ink-2">{what}…</div>
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div role="alert" className="rounded-lg border border-line bg-risk-wash p-4 text-sm">
      <strong className="text-risk">Could not load.</strong> {msg}
    </div>
  )
}

export function HumanFlag({ reason }: { reason?: string | null }) {
  if (!reason) return null
  return (
    <div className="flex items-start gap-2 rounded-lg border border-line bg-[rgba(244,166,0,0.12)] px-3 py-2 text-sm">
      <span aria-hidden className="mt-0.5 font-bold text-warn">!</span>
      <span>
        <strong>Needs a person:</strong> {reason}
      </span>
    </div>
  )
}

export function Meter({ value, tone = 'neutral', label }: { value: number; tone?: 'neutral' | 'risk'; label: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100
  return (
    <div role="meter" aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}
      className="h-2 w-full overflow-hidden rounded-full bg-[color:var(--series-1-wash)]">
      <div className="h-full rounded-full" style={{ width: `${pct}%`, background: tone === 'risk' ? 'var(--risk)' : 'var(--series-1)' }} />
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string; shape?: 'square' | 'line' | 'dot' }[] }) {
  return (
    <div className="flex flex-wrap items-center gap-4 text-sm text-ink-2">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          <span aria-hidden className={i.shape === 'line' ? 'h-0.5 w-4' : i.shape === 'dot' ? 'h-2.5 w-2.5 rounded-full' : 'h-3 w-3 rounded-sm'}
            style={{ background: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  )
}

export function Th({ children, right = false }: { children?: ReactNode; right?: boolean }) {
  return <th className={`border-b border-line px-3 py-2 text-xs font-medium uppercase tracking-wide text-ink-3 ${right ? 'text-right' : 'text-left'}`}>{children}</th>
}

export function Td({ children, right = false, className = '' }: { children?: ReactNode; right?: boolean; className?: string }) {
  return <td className={`border-b border-line px-3 py-2.5 align-top ${right ? 'tnum text-right' : ''} ${className}`}>{children}</td>
}
