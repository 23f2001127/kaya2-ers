import { useEffect, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { TimelinePoint } from '../types/api'
import { fmtDate, fmtMoney, fmtPct } from '../lib/format'

interface Props {
  points: TimelinePoint[]
  index: number
  onChange: (i: number) => void
}

/** Scrub through simulated days; the strip shows P(on time) per day with the selected day marked. */
export function TimelineSlider({ points, index, onChange }: Props) {
  const [playRequested, setPlaying] = useState(false)
  const playing = playRequested && index < points.length - 1
  useEffect(() => {
    if (!playing) return
    const t = setTimeout(() => onChange(index + 1), 450)
    return () => clearTimeout(t)
  }, [playing, index, onChange])

  if (points.length < 2) {
    return (
      <p className="text-sm text-ink-2">
        One stored run so far. Run <code className="rounded bg-surface-2 px-1">ers replay --project &lt;id&gt;</code> to fill the timeline.
      </p>
    )
  }
  const cur = points[index]
  const data = points.map((p, i) => ({ i, as_of: p.as_of, p: p.p_on_time * 100, cost: p.expected_delay_cost }))
  return (
    <div>
      <div className="flex items-center gap-4">
        <button type="button" onClick={() => {
          if (index >= points.length - 1) onChange(0)
          setPlaying(!playing)
        }}
          className="h-9 w-20 shrink-0 rounded-md border border-line bg-surface-2 text-sm font-medium hover:bg-surface">
          {playing ? 'Pause' : 'Play'}
        </button>
        <input type="range" min={0} max={points.length - 1} value={index} aria-label="Simulated day"
          aria-valuetext={fmtDate(cur.as_of)}
          onChange={(e) => {
            setPlaying(false)
            onChange(Number(e.target.value))
          }} className="w-full" />
        <div className="w-72 shrink-0 text-right">
          <div className="font-semibold">{fmtDate(cur.as_of)}</div>
          <div className="tnum text-sm text-ink-2">day {index + 1} of {points.length} · {cur.n_events} vendor statements</div>
        </div>
      </div>
      <div className="mt-3 h-[150px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 300, bottom: 0, left: 56 }}
            onClick={(e) => {
              const i = (e as unknown as { activeTooltipIndex?: number })?.activeTooltipIndex
              if (typeof i === 'number') onChange(i)
            }}>
            <XAxis dataKey="i" hide />
            <YAxis domain={[0, Math.min(100, Math.ceil((Math.max(...data.map((d) => d.p)) + 5) / 10) * 10)]} tickFormatter={(v) => `${v}%`}
              tick={{ fill: 'var(--ink-2)', fontSize: 12 }} axisLine={false} tickLine={false} width={40} />
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <Area dataKey="p" stroke="none" fill="var(--series-1-wash)" isAnimationActive={false} />
            <Line dataKey="p" stroke="var(--series-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <ReferenceLine x={index} stroke="var(--ink)" strokeWidth={2} />
            <Tooltip cursor={{ stroke: 'var(--axis)' }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const d = payload[0].payload as (typeof data)[number]
              return (
                <div className="rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-lg">
                  <div className="font-medium">{fmtDate(d.as_of)}</div>
                  <div className="tnum text-ink-2">P(on time) {fmtPct(d.p / 100)} · E[delay cost] {fmtMoney(d.cost)}</div>
                </div>
              )
            }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-1 flex justify-between pl-24 pr-[300px] text-xs text-ink-3">
        <span>{fmtDate(points[0].as_of)} · P(on time) {fmtPct(points[0].p_on_time)}</span>
        <span>{fmtDate(points[points.length - 1].as_of)} · {fmtPct(points[points.length - 1].p_on_time)}</span>
      </div>
    </div>
  )
}
