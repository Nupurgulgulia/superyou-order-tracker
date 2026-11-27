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
}

export interface Trace { src_file: string; src_sheet: string; src_row: number }
export interface BehindLine extends Trace { po_line_id: string; sku: string; sku_name: string; value: number; outcome: string; current_status: string }
export interface BehindPo { po_id: string; buyer: string; channel: string; warehouse: string; po_date: string; value: number; lines: BehindLine[] }

export interface PoSummary { po_id: string; buyer: string; channel: string; warehouse: string; po_date: string; raised: number; accepted: number; pending: number; lost: number; lines: number; outcome: string }

export interface StatusEvent { id: number; po_line_id: string; status: string; timestamp: string; qty: number | null; value_paise: number | null; source_system: string; src_sheet: string | null; src_row: number | null }
export interface LedgerLine extends Trace {
  po_line_id: string; sku: string; sku_name: string;
  qty_ordered: number; qty_reserved: number | null; qty_packed: number | null; qty_dispatched: number | null; qty_accepted: number; qty_rejected: number;
  raised_paise: number; accepted_paise: number; pending_paise: number; lost_paise: number;
  current_status: string; outcome: string; closed: number; close_reason: string | null; reschedule_count: number;
  appointment_date: string | null; grn_date: string | null; events: StatusEvent[];
}
export interface Stage { status: string; reached_lines: number; total_lines: number; first_date: string | null; last_date: string | null; qty: number | null; value_paise: number | null }
export interface DqIssue { id: number; severity: string; check_name: string; message: string; action: string; src_file: string; src_sheet: string | null; src_row: number | null; po_id: string | null }
export interface PoDetail {
  header: Record<string, string | number | null> & Trace;
  lines: LedgerLine[]; stages: Stage[]; side_events: string[];
  appointments: (Trace & { appointment_date: string; slot: string; booked_date: string })[];
  shipments: (Trace & { shipment_id: string; transporter: string; dispatch_ts: string; eta: string; delivered_ts: string | null })[];
  remarks: (Trace & { date: string; source: string; text: string })[];
  totals: Record<Measure, number>; balances: boolean; outcome: string; dq_issues: DqIssue[];
}

async function get<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v) q.set(k, v); });
  const res = await fetch(`/api${path}${q.toString() ? `?${q}` : ""}`);
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json();
}

export interface Filters { basis: Basis; channel?: string; warehouse?: string; week?: string }

export const api = {
  meta: () => get<Meta>("/meta"),
  bridge: (f: Filters) => get<Bridge>("/bridge", { ...f }),
  behind: (measure: Measure, f: Filters) => get<{ measure: Measure; total: number; pos: BehindPo[] }>("/bridge/pos", { measure, ...f }),
  search: (q: string) => get<PoSummary[]>("/pos", { q }),
  po: (id: string) => get<PoDetail>(`/pos/${encodeURIComponent(id)}`),
  dq: () => get<DqIssue[]>("/data-quality"),
};
