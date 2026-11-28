// Typed client for the FastAPI backend. Money is integer paise.

export type Measure = "raised" | "accepted" | "pending" | "lost";
export type Basis = "po_date" | "appointment_date" | "grn_date";

export interface Meta {
  loaded: boolean;
  synthetic: boolean;
  dataset: Record<string, string>;
  default_basis: Basis;
  bases: Basis[];
  channels: string[];
  warehouses: string[];
  weeks: Record<Basis, string[]>;
  dq_counts: Record<string, number>;
  buyers: string[];
  buyer_warehouses: string[];
  read_only: boolean;
  risk_calibrated: boolean;
  taxonomy_status: string;
  llm_enabled: boolean;
}

export interface Figures {
  raised: number; accepted: number; pending: number; lost: number;
  balances: boolean; po_count: number; line_count: number;
}
export interface Group extends Figures { key: string }
export interface Bridge {
  basis: Basis;
  totals: Figures;
  balances: boolean;
  by_week: Group[]; by_channel: Group[]; by_warehouse: Group[];
  value_at_risk: { lines: number; pos: number; value_paise: number };
}

export interface Trace { src_file: string; src_sheet: string; src_row: number }
export interface BehindLine extends Trace { po_line_id: string; sku: string; sku_name: string; value: number; outcome: string; current_status: string }
export interface BehindPo { po_id: string; buyer: string; channel: string; warehouse: string; po_date: string; value: number; lines: BehindLine[] }

export interface PoSummary { po_id: string; buyer: string; channel: string; warehouse: string; po_date: string; raised: number; accepted: number; pending: number; lost: number; lines: number; outcome: string; flagged_lines: number }

export interface RiskFlag { id: number; po_line_id: string; rule_id: string; label: string; severity: number; evidence: string; value_at_risk_paise: number; days_to_appointment: number | null }
export interface LossComponentRow extends Trace { component_id: string; po_line_id: string; kind: string; kind_label: string; qty: number | null; value_paise: number; source_code: string | null; owner: string | null; reason: string | null; status: string | null; evidence_text: string | null; method: string | null; tagger: string | null }

export interface StatusEvent { id: number; po_line_id: string; status: string; timestamp: string; qty: number | null; value_paise: number | null; source_system: string; src_sheet: string | null; src_row: number | null }
export interface LedgerLine extends Trace {
  po_line_id: string; sku: string; sku_name: string;
  qty_ordered: number; qty_reserved: number | null; qty_packed: number | null; qty_dispatched: number | null; qty_accepted: number; qty_rejected: number;
  raised_paise: number; accepted_paise: number; pending_paise: number; lost_paise: number;
  current_status: string; outcome: string; closed: number; close_reason: string | null; reschedule_count: number;
  appointment_date: string | null; grn_date: string | null; events: StatusEvent[];
  flags: RiskFlag[]; status_label: string; loss_components: LossComponentRow[];
}
export interface Stage { status: string; reached_lines: number; total_lines: number; applicable_lines: number; leg: string; first_date: string | null; last_date: string | null; qty: number | null; value_paise: number | null }
export interface DqIssue { id: number; severity: string; check_name: string; message: string; action: string; src_file: string; src_sheet: string | null; src_row: number | null; po_id: string | null }
export interface PoDetail {
  header: Record<string, string | number | null> & Trace;
  lines: LedgerLine[]; stages: Stage[]; side_events: string[];
  appointments: (Trace & { appointment_date: string; slot: string; booked_date: string })[];
  shipments: (Trace & { shipment_id: string; transporter: string; dispatch_ts: string; eta: string; delivered_ts: string | null })[];
  remarks: (Trace & { date: string; source: string; text: string })[];
  inbound: (Trace & { sku: string; manufacturer: string | null; cm_dispatch_date: string | null; expected_receipt_date: string | null; received_date: string | null; qty_inbound: number | null; warehouse: string | null })[];
  totals: Record<Measure, number>; balances: boolean; outcome: string; dq_issues: DqIssue[];
  risk: { flags: RiskFlag[]; value_at_risk_paise: number; calibrated: boolean };
}

export interface RiskItem extends Trace {
  po_line_id: string; po_id: string; sku: string; sku_name: string; buyer: string; channel: string; warehouse: string;
  appointment_date: string | null; days_to_appointment: number | null; value_at_risk_paise: number; status_label: string; flags: RiskFlag[];
}
export interface RiskRule { id: string; label: string; description: string; severity: number; thresholds: Record<string, unknown> }
export interface RiskList { items: RiskItem[]; value_at_risk_paise: number; lines: number; pos: number; calibrated: boolean; rules: RiskRule[]; skipped: { rule_id: string; message: string; lines: number }[] }

export interface CauseGroup { key: string; value_paise: number; count: number; share: number; cumulative_share: number }
export interface CauseSummary {
  total_lost_paise: number; bridge_lost_paise: number; balances: boolean; components: number;
  by_owner: CauseGroup[]; by_reason: CauseGroup[];
  matrix: { owners: string[]; reasons: string[]; cells: { owner: string; reason: string; value_paise: number }[] };
  unknown_paise: number; unknown_share: number; awaiting_review_paise: number; awaiting_review_share: number;
}
export interface CauseComponent extends Trace {
  component_id: string; po_line_id: string; kind: string; kind_label: string; qty: number | null; value_paise: number; source_code: string | null;
  po_id: string; sku: string; sku_name: string; buyer: string; tag_id: number | null; owner: string; reason: string; confidence: number | null;
  method: string | null; tagger: string | null; evidence_text: string | null; needs_review: number | null; status: string | null;
}
export interface ReviewItem extends Trace {
  tag_id: number; component_id: string; owner: string; reason: string; confidence: number; method: string; tagger: string; evidence_text: string;
  status: string; reviewer_note: string | null; kind: string; kind_label: string; qty: number | null; value_paise: number; source_code: string | null;
  po_id: string; sku: string; sku_name: string; buyer: string; qty_ordered: number; qty_dispatched: number | null; qty_rejected: number;
  remarks: (Omit<Trace, "src_file"> & { text: string })[];
}
export interface ReviewQueue { items: ReviewItem[]; reviewed: number; total: number; waiting_paise: number; read_only: boolean }
export interface ClassMetric { label: string; support: number; predicted: number; correct: number; precision: number | null; recall: number | null; f1: number | null; small: boolean }
export interface Accuracy {
  available: boolean; message?: string; precomputed?: boolean; source?: string; synthetic?: boolean; remarks_mode?: string;
  n: number; correct: number; accuracy: number | null; owner_correct: number; owner_accuracy: number | null; reason_correct: number; reason_accuracy: number | null;
  value_paise: number; value_correct_paise: number; rupee_weighted_accuracy: number | null;
  per_owner: ClassMetric[]; per_reason: ClassMetric[];
  confusion_owner: { labels: string[]; matrix: number[][] }; confusion_reason: { labels: string[]; matrix: number[][] };
  by_method: { method: string; n: number; correct: number; accuracy: number | null; small: boolean }[];
  coverage: { count: number; value_paise: number; share_of_value: number | null; definition: string };
  review_rate: { count: number; share_of_count: number | null; value_paise: number; share_of_value: number | null };
  components: number; lost_paise: number; sample_rows: number; unmatched_sample_rows: number; warnings: string[];
}
export interface Taxonomy { owners: string[]; reasons: string[]; status: string; kinds: Record<string, string> }
export type ReviewAction = "confirm" | "change" | "mark_unknown";
export interface ReviewBody { action: ReviewAction; owner?: string; reason?: string; note?: string }

async function get<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v) q.set(k, v); });
  const res = await fetch(`/api${path}${q.toString() ? `?${q}` : ""}`);
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json();
}

export type WarehouseBasis = "dispatch" | "buyer";
export interface Filters { basis: Basis; channel?: string; warehouse?: string; week?: string; buyer?: string; warehouse_basis?: WarehouseBasis }

export const api = {
  meta: () => get<Meta>("/meta"),
  bridge: (f: Filters) => get<Bridge>("/bridge", { ...f }),
  behind: (measure: Measure, f: Filters) => get<{ measure: Measure; total: number; pos: BehindPo[] }>("/bridge/pos", { measure, ...f }),
  search: (q: string) => get<PoSummary[]>("/pos", { q }),
  po: (id: string) => get<PoDetail>(`/pos/${encodeURIComponent(id)}`),
  dq: () => get<DqIssue[]>("/data-quality"),
  risk: (f: Filters & { rule?: string; label?: string }) => get<RiskList>("/risk", { ...f }),
  cause: (f: Filters) => get<CauseSummary>("/cause", { ...f }),
  causeComponents: (f: Filters & { owner?: string; reason?: string; kind?: string }) =>
    get<{ total_paise: number; components: CauseComponent[] }>("/cause/components", { ...f }),
  reviewQueue: (status = "needs_review") => get<ReviewQueue>("/review-queue", { status }),
  review: async (tagId: number, body: ReviewBody) => {
    const res = await fetch(`/api/tags/${tagId}/review`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
    return res.json();
  },
  accuracy: () => get<Accuracy>("/accuracy"),
  taxonomy: () => get<Taxonomy>("/taxonomy"),
};
