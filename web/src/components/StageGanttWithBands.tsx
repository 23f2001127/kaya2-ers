import { useLayoutEffect, useRef, useState } from 'react'
import type { ItemDetail } from '../types/api'
import { fmtDate, fmtMonth, fromDay, stageLabel, toDay } from '../lib/format'
import { Legend } from './ui'

const ORDER = ['SUBMITTAL_PREP', 'SUBMITTAL_REVIEW', 'RELEASE', 'FABRICATION', 'FAT', 'SHIPPING', 'ON_SITE']

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [w, setW] = useState(900)
  useLayoutEffect(() => {
    if (!ref.current) return
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width))
    ro.observe(ref.current)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}

interface Row {
  stage: string
  kind: 'done' | 'open' | 'absorbed'
  start: number
  finish: number
  lo?: number
  hi?: number
  planned?: number
}

/** One row per stage: actual bars for completed stages; for open ones a bar to the median finish with the
 * simulated P10–P90 finish band. Today and the required-on-job (ROJ) date are marked. */
export function StageGanttWithBands({ detail, asOf }: { detail: ItemDetail; asOf: string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const recs = Object.fromEntries(detail.item.stages.map((s) => [s.stage, s]))
  const bands = detail.stage_bands
  const today = toDay(asOf)
  const rows: Row[] = []
  let prev = today
  for (const st of ORDER) {
    const r = recs[st]
    if (!r) continue
    const planned = r.planned_finish ? toDay(r.planned_finish) : undefined
    if (r.status === 'COMPLETE' && r.actual_finish) {
      const f = toDay(r.actual_finish)
      rows.push({ stage: st, kind: 'done', start: r.actual_start ? toDay(r.actual_start) : f, finish: f, planned })
      prev = f
      continue
    }
    const b = bands[st]
    if (!b) {
      rows.push({ stage: st, kind: 'absorbed', start: prev, finish: prev, planned })
      continue
    }
    const start = r.status === 'IN_PROGRESS' && r.actual_start ? toDay(r.actual_start) : prev
    const f = toDay(b.p50)
    rows.push({ stage: st, kind: 'open', start: Math.min(start, f), finish: f, lo: toDay(b.p10), hi: toDay(b.p90), planned })
    prev = f
  }
  const roj = toDay(detail.item.roj_date)
  const all = rows.flatMap((r) => [r.start, r.finish, r.hi ?? r.finish, r.planned ?? r.finish]).concat([today, roj])
  const lo = Math.min(...all) - 10
  const hi = Math.max(...all) + 10
  const L = 190
  const R = 24
  const rowH = 38
  const H = rows.length * rowH + 44
  const x = (d: number) => L + ((d - lo) / (hi - lo)) * (width - L - R)

  const months: number[] = []
  const d0 = new Date(lo * 86_400_000)
  const cur = new Date(Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() + 1, 1))
  const step = (hi - lo) / 30 > 12 ? 6 : (hi - lo) / 30 > 6 ? 3 : 1
  while (cur.getTime() / 86_400_000 < hi) {
    if (cur.getUTCMonth() % step === 0) months.push(cur.getTime() / 86_400_000)
    cur.setUTCMonth(cur.getUTCMonth() + 1)
  }

  return (
    <div ref={ref}>
      <Legend items={[
        { label: 'Completed (actual)', color: 'var(--ink-3)' },
        { label: 'Open: to median finish', color: 'var(--series-1)' },
        { label: 'P10–P90 finish', color: 'var(--series-1-wash)' },
        { label: 'Planned finish', color: 'var(--ink)', shape: 'dot' },
      ]} />
      <svg width={width} height={H} role="img" aria-label={`Stage timeline for ${detail.item.item_id}`} className="mt-2 block">
        {months.map((m) => (
          <g key={m}>
            <line x1={x(m)} x2={x(m)} y1={18} y2={H - 6} stroke="var(--grid)" />
            <text x={x(m)} y={12} textAnchor="middle" fontSize={12} fill="var(--ink-2)">{fmtMonth(fromDay(m))}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const y = 26 + i * rowH
          return (
            <g key={r.stage}>
              <text x={0} y={y + 18} fontSize={14} fill="var(--ink)">{stageLabel(r.stage)}</text>
              {r.kind === 'open' && r.lo != null && r.hi != null && (
                <rect x={x(r.lo)} y={y + 4} width={Math.max(2, x(r.hi) - x(r.lo))} height={22} rx={4} fill="var(--series-1-wash)">
                  <title>{`${stageLabel(r.stage)} finish: P10 ${fmtDate(fromDay(r.lo))} · P50 ${fmtDate(fromDay(r.finish))} · P90 ${fmtDate(fromDay(r.hi))}`}</title>
                </rect>
              )}
              {r.kind !== 'absorbed' ? (
                <rect x={x(r.start)} y={y + 9} width={Math.max(3, x(r.finish) - x(r.start))} height={12} rx={4}
                  fill={r.kind === 'done' ? 'var(--ink-3)' : 'var(--series-1)'}>
                  <title>{`${stageLabel(r.stage)}: ${fmtDate(fromDay(r.start))} → ${fmtDate(fromDay(r.finish))}${r.kind === 'done' ? ' (actual)' : ' (median)'}`}</title>
                </rect>
              ) : (
                <text x={x(r.start) + 6} y={y + 19} fontSize={12} fill="var(--ink-3)">inside the vendor's committed milestone</text>
              )}
              {r.planned != null && (
                <circle cx={x(r.planned)} cy={y + 15} r={4} fill="var(--ink)" stroke="var(--surface)" strokeWidth={2}>
                  <title>{`Planned finish ${fmtDate(fromDay(r.planned))}`}</title>
                </circle>
              )}
            </g>
          )
        })}
        <line x1={x(today)} x2={x(today)} y1={18} y2={H - 6} stroke="var(--ink)" strokeWidth={1.5} />
        <text x={x(today) + 4} y={H - 8} fontSize={12} fill="var(--ink)">today</text>
        <line x1={x(roj)} x2={x(roj)} y1={18} y2={H - 6} stroke="var(--risk)" strokeWidth={2} />
        <text x={x(roj) + 4} y={H - 8} fontSize={12} fill="var(--risk)" fontWeight={600}>needed on site {fmtDate(detail.item.roj_date)}</text>
      </svg>
    </div>
  )
}
