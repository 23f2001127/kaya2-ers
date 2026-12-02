// Response shapes of the ERS API (ers/api/service.py). Model types come from the generated JSON-Schema types.
import type {
  ApprovalRecord,
  AwardRecommendation,
  ChaseItem,
  DriverBreakdown,
  EnergizationRisk,
  Item,
  ItemBelief,
  ItemRisk,
  PromiseEvent,
  Provenance,
  RecoveryPlan,
  ReviewTask,
  Vendor,
  VendorReliability,
} from './schema'

export type { Provenance, ItemRisk, EnergizationRisk, ChaseItem, Vendor, Item, PromiseEvent }

export interface Envelope<T> {
  specialist: string
  tool: string
  as_of: string
  result: T
  confidence: { score: number; basis: string; components?: Record<string, number> }
  needs_human: boolean
  human_reason?: string | null
  provenance: Provenance[]
  warnings?: string[]
  request_id: string
  timing_ms?: number
}

export interface ProjectRow {
  project_id: string
  initialized: boolean
  name?: string
  as_of?: string
  target?: string
  p_on_time?: number | null
  expected_delay_cost?: number | null
  last_run_id?: string | null
}

export interface Status {
  project_id: string
  as_of: string
  last_run_id: string | null
  p_on_time: number | null
  expected_delay_cost: number | null
  open_review_tasks: number
  pending_approvals: number
  committed_actions: string[]
  processed_events: number
  project: {
    project_id: string
    name: string
    as_of: string
    target_energization: string
    delay_cost_per_day: number
    recovery_budget: number
    halls: string[]
    energization_scope: string
  }
  n_items: number
  n_documents: number
  n_events: number
}

export interface Bin {
  start: string
  end: string
  p: number
  on_time: boolean
}

export interface Distribution {
  target: string
  as_of: string
  correlation_mode: string
  n_scenarios: number
  p_on_time: number
  quantile_dates: Record<string, string>
  expected_delay_cost: number
  cvar90_delay_cost: number
  bins: Bin[]
}

export interface RiskView {
  run_id: string
  as_of: string
  mode: 'copula' | 'independent'
  risk: EnergizationRisk
  distribution: Distribution | null
}

export interface TimelinePoint {
  as_of: string
  run_id: string
  p_on_time: number
  quantile_dates: Record<string, string>
  expected_delay_cost: number
  cvar90_delay_cost: number
  n_open_review_tasks: number
  top_items: string[]
  bins: Bin[] | null
  n_events: number
}

export interface ItemRow {
  item_id: string
  category: string
  vendor_id: string | null
  vendor_name: string | null
  roj_date: string
  description: string
  risk: ItemRisk | null
}

export interface ItemDetail {
  item: Item
  vendor: Vendor | null
  risk: ItemRisk | null
  belief: ItemBelief | null
  stage_bands: Record<string, Record<string, string>>
  promises: (PromiseEvent & { doc_subject: string | null; doc_sender: string | null })[]
  drivers: Envelope<DriverBreakdown> | { error: string } | null
  chases: ChaseItem[]
  actions: { action_id: string; kind: string; cost: number; description?: string | null }[]
}

export interface VendorRow {
  vendor: Vendor
  reliability: VendorReliability
  provenance: Provenance[]
  confidence: number
  needs_human: boolean
  items: string[]
  exposure: number
  density: { x: number; density: number }[]
}

export type PlannedAction = RecoveryPlan['chosen'][number] & {
  description: string | null
  approval_status: string | null
}

export interface PlanView {
  run_id: string
  plan: (Omit<RecoveryPlan, 'chosen'> & { chosen: PlannedAction[] }) | null
  committed: { action: { action_id: string; kind: string; item_id?: string | null; cost: number; description?: string | null } }[]
  decisions: ApprovalRecord[]
  catalog_size: number
}

export interface ChaseView {
  run_id: string
  calls: ChaseItem[]
  late_not_worth_calling: { item_id: string; vendor_id: string | null; evoi: number | null; p_late_vs_roj: number | null; criticality: number | null; shapley_cost: number | null; why: string }[]
  min_evoi: number
}

export type AwardView = AwardRecommendation & {
  package: Record<string, unknown>
  bids: { bid_id: string; vendor_id: string; price: number; quoted_lead_time_days?: number | null; quoted_date?: string | null }[]
}

export type ReviewRow = ReviewTask & {
  event: (PromiseEvent & Record<string, unknown>) | null
  doc_id: string | null
  candidates?: { item_id: string; score: number; vendor_id: string | null }[]
  resolution: { resolution: string; resolver: string; item_id?: string | null; dismissed?: boolean } | null
}

export interface AuditView {
  tool_calls: {
    id: number
    ts: string
    caller: string | null
    specialist: string | null
    tool: string
    needs_human: number | null
    confidence: number | null
    provenance_count: number | null
    timing_ms: number | null
    llm_model: string | null
    est_cost_usd: number | null
    error: string | null
  }[]
  approvals: ApprovalRecord[]
  review_resolutions: { task_id: string; resolution: string; resolver: string; item_id?: string | null }[]
}

export interface DocumentView {
  project_id: string
  document: { doc_id: string; kind: string; received_at: string; sender?: string | null; subject?: string | null; text: string; source_path: string }
  status: string
  highlights: { start: number; end: number; event_id: string; item_id: string | null; stage: string; promised_date: string | null; event_type: string; flags: string[] }[]
}

export interface IngestResult {
  doc_id: string
  new_events: PromiseEvent[]
  p_on_time: { before: number; after: number }
  expected_delay_cost: { before: number; after: number }
  items_moved: { item_id: string; before: string; after: string; days: number }[]
  run_id: string
}
