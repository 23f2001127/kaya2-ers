import {
  CartesianGrid,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useNavigate, useParams } from 'react-router-dom'
import type { ItemDetail } from '../types/api'
import { fmtDate, fmtMonth, fromDay, stageLabel, toDay } from '../lib/format'
import { Legend } from './ui'

const SLOTS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)']
const ORDER = ['SUBMITTAL_PREP', 'SUBMITTAL_REVIEW', 'RELEASE', 'FABRICATION', 'FAT', 'SHIPPING', 'ON_SITE']

/**
 * Promise drift: each dot is a vendor statement (x = when it was said, y = the date promised). A rising staircase is
 * a vendor slipping. The shaded band is our fused belief (P10–P90) for the same milestone as of today.
 */
export function PromiseDriftChart({ detail, asOf }: { detail: ItemDetail; asOf: string }) {
  const nav = useNavigate()
  const { pid } = useParams()
  const proms = detail.promises.filter((p) => p.promised_date && p.event_type === 'PROMISE')
  if (proms.length === 0) {
    return <p className="text-ink-2">No dated vendor commitments for this item yet.</p>
  }
  const stages = ORDER.filter((s) => proms.some((p) => p.stage === s)).slice(0, 4)
  const color = (s: string) => SLOTS[stages.indexOf(s)] ?? 'var(--ink-3)'
  // our belief for the milestone promised most often that has its own simulated node (ON_SITE breaks ties)
  const withBand = stages.filter((s) => detail.stage_bands[s])
  const bandStage = [...(withBand.length ? withBand : ['ON_SITE'])].sort((a, b) =>
    proms.filter((p) => p.stage === b).length - proms.filter((p) => p.stage === a).length || (b === 'ON_SITE' ? 1 : 0) - (a === 'ON_SITE' ? 1 : 0))[0]
  const band = detail.stage_bands[bandStage]
  const series = stages.map((s) => ({
    stage: s,
    data: proms.filter((p) => p.stage === s).map((p) => ({
      x: toDay(p.stated_at), y: toDay(p.promised_date!), quote: p.raw_quote, doc: p.doc_id, span: p.quote_span, stated: p.stated_at, promised: p.promised_date!,
    })),
  }))
  const xs = proms.map((p) => toDay(p.stated_at)).concat([toDay(asOf)])
  const ys = proms.map((p) => toDay(p.promised_date!)).concat(band ? [toDay(band.p10), toDay(band.p90)] : [])
  const xd: [number, number] = [Math.min(...xs) - 7, Math.max(...xs) + 7]
  const yd: [number, number] = [Math.min(...ys) - 20, Math.max(...ys) + 20]

  return (
    <div>
      <Legend items={[
        ...stages.map((s) => ({ label: `Promised: ${stageLabel(s)}`, color: color(s), shape: 'dot' as const })),
        ...(band ? [{ label: `Our belief now: ${stageLabel(bandStage)} (P10–P90)`, color: 'var(--risk-wash)' }] : []),
      ]} />
      <ResponsiveContainer width="100%" height={300}>
        <ScatterChart margin={{ top: 16, right: 24, bottom: 8, left: 8 }}>
          <CartesianGrid stroke="var(--grid)" />
          <XAxis type="number" dataKey="x" domain={xd} tickFormatter={(d) => fmtDate(fromDay(d), { year: false })}
            tick={{ fill: 'var(--ink-2)', fontSize: 13 }} axisLine={{ stroke: 'var(--axis)' }} tickLine={false}
            label={{ value: 'When the vendor said it', position: 'insideBottom', offset: -4, fill: 'var(--ink-3)', fontSize: 12 }} height={40} />
          <YAxis type="number" dataKey="y" domain={yd} tickFormatter={(d) => fmtMonth(fromDay(d))}
            tick={{ fill: 'var(--ink-2)', fontSize: 13 }} axisLine={false} tickLine={false} width={84} />
          {band && <ReferenceArea y1={toDay(band.p10)} y2={toDay(band.p90)} fill="var(--risk)" fillOpacity={0.1} stroke="none" ifOverflow="extendDomain" />}
          {band && <ReferenceLine y={toDay(band.p50)} stroke="var(--risk)" strokeWidth={1.5}
            label={{ value: `our median ${fmtDate(band.p50)}`, position: 'insideBottomRight', fill: 'var(--risk)', fontSize: 12 }} />}
          <ReferenceLine x={toDay(asOf)} stroke="var(--ink)" label={{ value: 'today', position: 'insideTopRight', fill: 'var(--ink)', fontSize: 12 }} />
          <Tooltip cursor={false} content={({ active, payload }) => {
            if (!active || !payload?.length) return null
            const d = payload[0].payload as (typeof series)[number]['data'][number]
            return (
              <div className="max-w-sm rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-lg">
                <div className="font-medium">Said {fmtDate(d.stated)} → promised {fmtDate(d.promised)}</div>
                <div className="mt-1 italic text-ink-2">“{d.quote}”</div>
                <div className="mt-1 text-xs text-ink-3">click to open {d.doc}</div>
              </div>
            )
          }} />
          {series.map((s) => (
            <Scatter key={s.stage} data={s.data} fill={color(s.stage)} line={{ stroke: color(s.stage), strokeWidth: 2 }}
              lineType="joint" isAnimationActive={false} cursor="pointer"
              shape={(p: { cx?: number; cy?: number }) => <circle cx={p.cx} cy={p.cy} r={5} fill={color(s.stage)} stroke="var(--surface)" strokeWidth={2} />}
              onClick={(d: { payload?: { doc: string; span: [number, number] } }) => {
                if (d?.payload) nav(`/p/${pid}/documents/${d.payload.doc}?span=${d.payload.span[0]}-${d.payload.span[1]}`)
              }} />
          ))}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  )
}
