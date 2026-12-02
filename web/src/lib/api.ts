// Data access: the FastAPI backend through /api, or the dumped fixture JSON when VITE_FIXTURES=1.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type {
  AuditView,
  AwardView,
  ChaseView,
  DocumentView,
  Envelope,
  IngestResult,
  ItemDetail,
  ItemRow,
  PlanView,
  ProjectRow,
  ReviewRow,
  RiskView,
  Status,
  TimelinePoint,
  VendorRow,
} from '../types/api'

export const FIXTURES = import.meta.env.VITE_FIXTURES === '1'
const fixtureFiles = import.meta.glob('../fixtures/**/*.json', { import: 'default' })

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Route → fixture file (mirrors ers/api/fixtures.py). */
function fixturePath(path: string): string {
  const u = new URL(path, 'http://x')
  const p = u.pathname
  const q = u.searchParams
  if (p === '/projects') return 'projects.json'
  const doc = p.match(/^\/documents\/([^/]+)$/)
  if (doc) return `${q.get('project_id')}/documents/${doc[1]}.json`
  const m = p.match(/^\/projects\/([^/]+)\/(.+)$/)
  if (!m) throw new ApiError(404, `no fixture for ${path}`)
  const [, pid, rest] = m
  if (rest === 'risk') return `${pid}/${q.get('as_of') ? 'risk' : q.get('mode') === 'independent' ? 'risk-independent' : 'risk'}.json`
  if (rest === 'award') return `${pid}/award-${Number(q.get('risk_aversion') ?? 0)}.json`
  if (rest === 'review-tasks') return `${pid}/${q.get('status') === 'ALL' ? 'review-tasks-all' : 'review-tasks'}.json`
  return `${pid}/${rest}.json`
}

async function get<T>(path: string): Promise<Envelope<T>> {
  if (FIXTURES) {
    const key = `../fixtures/${fixturePath(path)}`
    const load = fixtureFiles[key]
    if (!load) throw new ApiError(404, `fixture missing: ${key.slice(12)}`)
    return (await load()) as Envelope<T>
  }
  const r = await fetch(`/api${path}`)
  if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}

async function post<T>(path: string, body: unknown): Promise<Envelope<T>> {
  if (FIXTURES) throw new ApiError(405, 'Offline fixture mode is read-only. Start the API to make changes.')
  const r = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}

const q = encodeURIComponent

export const useProjects = () => useQuery({ queryKey: ['projects'], queryFn: () => get<ProjectRow[]>('/projects') })
export const useStatus = (pid: string) =>
  useQuery({ queryKey: [pid, 'status'], queryFn: () => get<Status>(`/projects/${q(pid)}/status`) })
export const useRisk = (pid: string, mode: 'copula' | 'independent' = 'copula') =>
  useQuery({ queryKey: [pid, 'risk', mode], queryFn: () => get<RiskView>(`/projects/${q(pid)}/risk?mode=${mode}`) })
export const useTimeline = (pid: string) =>
  useQuery({ queryKey: [pid, 'timeline'], queryFn: () => get<TimelinePoint[]>(`/projects/${q(pid)}/timeline`) })
export const useItems = (pid: string) =>
  useQuery({ queryKey: [pid, 'items'], queryFn: () => get<ItemRow[]>(`/projects/${q(pid)}/items`) })
export const useItem = (pid: string, itemId: string) =>
  useQuery({ queryKey: [pid, 'item', itemId], queryFn: () => get<ItemDetail>(`/projects/${q(pid)}/items/${q(itemId)}`) })
export const useVendors = (pid: string) =>
  useQuery({ queryKey: [pid, 'vendors'], queryFn: () => get<VendorRow[]>(`/projects/${q(pid)}/vendors`) })
export const usePlan = (pid: string) =>
  useQuery({ queryKey: [pid, 'plan'], queryFn: () => get<PlanView>(`/projects/${q(pid)}/plan`) })
export const useChases = (pid: string) =>
  useQuery({ queryKey: [pid, 'chases'], queryFn: () => get<ChaseView>(`/projects/${q(pid)}/chases`) })
export const useAward = (pid: string, lambda: number) =>
  useQuery({
    queryKey: [pid, 'award', lambda],
    queryFn: () => get<AwardView>(`/projects/${q(pid)}/award?risk_aversion=${lambda}`),
    placeholderData: (prev) => prev,
  })
export const useReviewTasks = (pid: string, status: 'OPEN' | 'ALL') =>
  useQuery({
    queryKey: [pid, 'review', status],
    queryFn: () => get<ReviewRow[]>(`/projects/${q(pid)}/review-tasks?status=${status}`),
  })
export const useAudit = (pid: string) =>
  useQuery({ queryKey: [pid, 'audit'], queryFn: () => get<AuditView>(`/projects/${q(pid)}/audit?limit=200`) })
export const useDocument = (pid: string, docId: string) =>
  useQuery({
    queryKey: [pid, 'doc', docId],
    queryFn: () => get<DocumentView>(`/documents/${q(docId)}?project_id=${q(pid)}`),
  })

/** Every write changes the project's picture: refetch everything for it afterwards. */
function useProjectMutation<A, T>(pid: string, fn: (a: A) => Promise<Envelope<T>>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ predicate: (x) => x.queryKey[0] === pid || x.queryKey[0] === 'projects' }),
  })
}

export const useApprove = (pid: string) =>
  useProjectMutation(pid, (a: { approvalId: string; approver: string; decision: 'APPROVE' | 'REJECT' }) =>
    post<Record<string, unknown>>(`/approvals/${q(a.approvalId)}`, {
      approver: a.approver,
      decision: a.decision,
      idempotency_key: `ui:${a.approvalId}:${a.decision}`,
      project_id: pid,
    }),
  )

export const useResolve = (pid: string) =>
  useProjectMutation(
    pid,
    (a: { taskId: string; resolution: string; resolver: string; dismiss?: boolean; itemId?: string | null }) =>
      post(`/review-tasks/${q(a.taskId)}/resolve`, {
        resolution: a.resolution,
        resolver: a.resolver,
        dismiss: a.dismiss ?? false,
        item_id: a.itemId ?? null,
        project_id: pid,
      }),
  )

export const useIngest = (pid: string) =>
  useProjectMutation(pid, (a: { text: string; sender?: string; subject?: string; kind?: string }) =>
    post<IngestResult>(`/projects/${q(pid)}/documents`, a),
  )

export const useRunNow = (pid: string) => useProjectMutation(pid, () => post(`/projects/${q(pid)}/run`, {}))
