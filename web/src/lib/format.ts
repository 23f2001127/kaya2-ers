const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2029-09-14" → "14 Sep 2029" (dates are calendar dates; never shifted by time zone). */
export function fmtDate(iso: string | null | undefined, opts: { year?: boolean } = {}): string {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return opts.year === false ? `${d} ${MONTHS[m - 1]}` : `${d} ${MONTHS[m - 1]} ${y}`
}

export function fmtMonth(iso: string): string {
  const [y, m] = iso.slice(0, 10).split('-').map(Number)
  return `${MONTHS[m - 1]} ${y}`
}

export function toDay(iso: string): number {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return Date.UTC(y, m - 1, d) / 86_400_000
}

export function fromDay(day: number): string {
  return new Date(Math.round(day) * 86_400_000).toISOString().slice(0, 10)
}

export function daysBetween(a: string, b: string): number {
  return Math.round(toDay(b) - toDay(a))
}

export function fmtMoney(x: number | null | undefined, opts: { sign?: boolean } = {}): string {
  if (x == null || Number.isNaN(x)) return '—'
  const s = x < 0 ? '−' : opts.sign && x > 0 ? '+' : ''
  const a = Math.abs(x)
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(2)}B`
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`
  if (a >= 1e3) return `${s}$${(a / 1e3).toFixed(a >= 1e5 ? 0 : 1)}k`
  return `${s}$${a.toFixed(0)}`
}

export function fmtPct(x: number | null | undefined, digits = 0): string {
  if (x == null || Number.isNaN(x)) return '—'
  return `${(x * 100).toFixed(digits)}%`
}

export function fmtPp(x: number): string {
  const v = x * 100
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} pts`
}

export function fmtDays(x: number | null | undefined): string {
  if (x == null || Number.isNaN(x)) return '—'
  return `${Math.round(x)} d`
}

export function stageLabel(s: string): string {
  return s
    .toLowerCase()
    .split('_')
    .map((w, i) => (i === 0 ? w[0].toUpperCase() + w.slice(1) : w))
    .join(' ')
    .replace('Fat', 'Factory test (FAT)')
    .replace('On site', 'On site')
}

export function labelCase(s: string): string {
  return s.toLowerCase().replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}
