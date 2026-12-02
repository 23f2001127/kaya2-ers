import { NavLink, Navigate, Outlet, Route, Routes, useParams } from 'react-router-dom'
import { ProbabilityHeader } from './components/ProbabilityHeader'
import { ErrorBox, Loading } from './components/ui'
import { useProjects } from './lib/api'
import { useTheme } from './lib/theme'
import { AwardPage } from './pages/AwardPage'
import { ChasePage } from './pages/ChasePage'
import { DocumentPage } from './pages/DocumentPage'
import { EnergizationPage } from './pages/EnergizationPage'
import { ItemPage } from './pages/ItemPage'
import { RecoveryPage } from './pages/RecoveryPage'
import { ReviewPage } from './pages/ReviewPage'
import { RiskOwnersPage } from './pages/RiskOwnersPage'
import { VendorsPage } from './pages/VendorsPage'

const NAV = [
  ['energization', '1', 'Energization'],
  ['risk-owners', '2', 'Risk owners'],
  ['items', '3', 'Items'],
  ['vendors', '4', 'Vendors'],
  ['recovery', '5', 'Recovery plan'],
  ['chases', '6', 'Chase list'],
  ['award', '7', 'Award'],
  ['review', '8', 'Review & audit'],
] as const

function Shell() {
  const { pid = '' } = useParams()
  const projects = useProjects()
  const [theme, setTheme] = useTheme()
  return (
    <div className="flex h-full">
      <nav aria-label="Pages" className="flex w-60 shrink-0 flex-col border-r border-line bg-surface">
        <div className="px-5 pb-4 pt-5">
          <div className="text-[15px] font-semibold leading-tight">Energization Risk Suite</div>
          <div className="text-xs text-ink-3">long-lead equipment risk</div>
        </div>
        <ul className="flex-1 space-y-0.5 px-3">
          {NAV.map(([path, n, label]) => (
            <li key={path}>
              <NavLink to={path === 'items' ? `/p/${pid}/risk-owners` : `/p/${pid}/${path}`}
                className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 py-2 text-[15px] ${isActive && path !== 'items' ? 'bg-surface-2 font-semibold text-ink' : 'text-ink-2 hover:bg-surface-2'}`}>
                <span className="tnum w-4 text-xs text-ink-3">{n}</span>{label}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="border-t border-line p-4">
          <label htmlFor="proj" className="text-xs text-ink-3">Project</label>
          <select id="proj" value={pid} onChange={(e) => (window.location.href = `/p/${e.target.value}/energization`)}
            className="mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
            {(projects.data?.result ?? [{ project_id: pid }]).map((p) => <option key={p.project_id} value={p.project_id}>{p.project_id}</option>)}
          </select>
          <div className="mt-3 flex gap-1 rounded-md bg-surface-2 p-0.5 text-xs" role="group" aria-label="Theme">
            {(['system', 'light', 'dark'] as const).map((t) => (
              <button key={t} type="button" aria-pressed={theme === t} onClick={() => setTheme(t)}
                className={`flex-1 rounded px-2 py-1 capitalize ${theme === t ? 'bg-surface font-semibold text-ink shadow-sm' : 'text-ink-2'}`}>{t}</button>
            ))}
          </div>
          <p className="mt-3 text-xs leading-snug text-ink-3">Synthetic data. Every number has a source: click the <span className="rounded-full border border-line px-1">i</span>.</p>
        </div>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <ProbabilityHeader />
        <main className="min-h-0 flex-1 overflow-auto px-8 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

function Home() {
  const p = useProjects()
  if (p.isLoading) return <Loading what="Finding projects" />
  if (p.error) return <div className="p-8"><ErrorBox error={p.error} /></div>
  const rows = p.data!.result
  const first = rows.find((r) => r.project_id === 'proj_42' && r.initialized) ?? rows.find((r) => r.initialized) ?? rows[0]
  if (!first) return <div className="p-8">No project found. Run <code>uv run ers generate --seed 42</code>.</div>
  return <Navigate to={`/p/${first.project_id}/energization`} replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/p/:pid" element={<Shell />}>
        <Route index element={<Navigate to="energization" replace />} />
        <Route path="energization" element={<EnergizationPage />} />
        <Route path="risk-owners" element={<RiskOwnersPage />} />
        <Route path="items/:itemId" element={<ItemPage />} />
        <Route path="vendors" element={<VendorsPage />} />
        <Route path="recovery" element={<RecoveryPage />} />
        <Route path="chases" element={<ChasePage />} />
        <Route path="award" element={<AwardPage />} />
        <Route path="review" element={<ReviewPage />} />
        <Route path="documents/:docId" element={<DocumentPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
