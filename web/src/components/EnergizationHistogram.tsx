import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Bin } from '../types/api'
import { fmtDate, fmtMonth, fmtPct } from '../lib/format'
import { Legend } from './ui'

interface Props {
  bins: Bin[]
  target: string
  p50?: string
  p80?: string
  height?: number
}

function binOf(bins: Bin[], iso?: string): string | undefined {
  if (!iso) return undefined
  const b = bins.find((x) => x.start <= iso && iso < x.end) ?? (iso < bins[0]?.start ? bins[0] : bins[bins.length - 1])
  return b?.start
}

/** Distribution of the energization date: on-time mass in blue, late mass in the risk colour, target line. */
export function EnergizationHistogram({ bins, target, p50, p80, height = 340 }: Props) {
  const data = bins.map((b) => ({ ...b, pct: b.p * 100 }))
  const tBin = binOf(bins, target)
  const width = bins.length > 1 ? Math.round((new Date(bins[1].start).getTime() - new Date(bins[0].start).getTime()) / 86_400_000) : 1
  const ticks = data.filter((_, i) => i % Math.max(1, Math.round(data.length / 8)) === 0).map((d) => d.start)
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <Legend items={[
          { label: 'Energized by target', color: 'var(--series-1)' },
          { label: 'Late', color: 'var(--risk)' },
          { label: 'Target', color: 'var(--ink)', shape: 'line' },
          { label: 'P50 / P80', color: 'var(--ink-3)', shape: 'line' },
        ]} />
        <span className="text-sm text-ink-3">bin width {width} day{width > 1 ? 's' : ''}</span>
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} margin={{ top: 28, right: 16, bottom: 4, left: 0 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="start" ticks={ticks} tickFormatter={fmtMonth} tick={{ fill: 'var(--ink-2)', fontSize: 13 }}
            axisLine={{ stroke: 'var(--axis)' }} tickLine={false} interval={0} />
          <YAxis tickFormatter={(v) => `${v}%`} tick={{ fill: 'var(--ink-2)', fontSize: 13 }} axisLine={false} tickLine={false} width={44} />
          <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null
            const b = payload[0].payload as Bin & { pct: number }
            return (
              <div className="rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-lg">
                <div className="font-medium">{fmtDate(b.start)} – {fmtDate(b.end)}</div>
                <div className="tnum text-ink-2">{fmtPct(b.p, 1)} of scenarios · {b.on_time ? 'on time' : 'late'}</div>
              </div>
            )
          }} />
          <Bar dataKey="pct" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false}>
            {data.map((d) => <Cell key={d.start} fill={d.on_time ? 'var(--series-1)' : 'var(--risk)'} />)}
          </Bar>
          {p50 && <ReferenceLine x={binOf(bins, p50)} stroke="var(--ink-3)" strokeDasharray="0" strokeWidth={1}
            label={{ value: `P50 ${fmtDate(p50)}`, position: 'top', fill: 'var(--ink-2)', fontSize: 12 }} />}
          {p80 && <ReferenceLine x={binOf(bins, p80)} stroke="var(--ink-3)" strokeWidth={1}
            label={{ value: `P80 ${fmtDate(p80)}`, position: 'insideTopRight', fill: 'var(--ink-2)', fontSize: 12 }} />}
          {tBin && <ReferenceLine x={tBin} stroke="var(--ink)" strokeWidth={2}
            label={{ value: `Target ${fmtDate(target)}`, position: 'insideTopLeft', fill: 'var(--ink)', fontSize: 13, fontWeight: 600 }} />}
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
