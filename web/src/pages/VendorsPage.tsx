import { useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { VendorCard } from '../components/VendorCard'
import { ErrorBox, Loading } from '../components/ui'
import { useVendors } from '../lib/api'

const SORTS = {
  exposure: { label: 'Risk exposure', fn: (a: number, b: number) => b - a },
  pis: { label: 'Integrity score (lowest first)', fn: (a: number, b: number) => a - b },
  bias: { label: 'Over-promising (most first)', fn: (a: number, b: number) => b - a },
} as const

export function VendorsPage() {
  const { pid = '' } = useParams()
  const v = useVendors(pid)
  const [sort, setSort] = useState<keyof typeof SORTS>('exposure')
  const rows = useMemo(() => {
    const all = [...(v.data?.result ?? [])]
    const key = (r: (typeof all)[number]) => (sort === 'exposure' ? r.exposure : sort === 'pis' ? r.reliability.pis : r.reliability.bias_mean)
    return all.sort((a, b) => SORTS[sort].fn(key(a), key(b)))
  }, [v.data, sort])
  const domain = useMemo<[number, number]>(() => {
    const xs = (v.data?.result ?? []).flatMap((r) => r.density.map((d) => d.x))
    const m = Math.max(0.1, ...xs.map(Math.abs))
    return [-m, m]
  }, [v.data])
  if (v.isLoading) return <Loading what="Scoring vendors" />
  if (v.error) return <ErrorBox error={v.error} />
  return (
    <div className="mx-auto max-w-[1500px] space-y-5">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Which vendor promises to believe</h1>
          <p className="mt-1 max-w-3xl text-ink-2">Learned from each vendor's record of promised vs actual dates (Bayesian, shrunk toward its category when data is thin). Positive bias means it delivers later than it says.</p>
        </div>
        <label className="text-sm text-ink-2">Sort by{' '}
          <select value={sort} onChange={(e) => setSort(e.target.value as keyof typeof SORTS)} className="ml-1 rounded-md border border-line bg-surface px-2 py-1.5 text-ink">
            {Object.entries(SORTS).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}
          </select>
        </label>
      </div>
      <div className="grid grid-cols-3 gap-5">
        {rows.map((r) => <VendorCard key={r.vendor.vendor_id} row={r} domain={domain} />)}
      </div>
    </div>
  )
}
