const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 0 });
const num = new Intl.NumberFormat("en-IN");

/** Paise -> "₹1,23,456" (paise shown only when non-zero). */
export const rupees = (paise: number | null | undefined) => (paise == null ? "–" : inr.format(paise / 100));
export const qty = (n: number | null | undefined) => (n == null ? "–" : num.format(n));
export const pct = (part: number, whole: number) => (whole ? `${((100 * part) / whole).toFixed(1)}%` : "–");

export function date(iso: string | null | undefined) {
  if (!iso) return "–";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function weekLabel(key: string) {
  if (!key || key === "Unassigned") return "No date";
  const s = new Date(`${key}T00:00:00`);
  const e = new Date(s); e.setDate(s.getDate() + 6);
  const f = (d: Date) => d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  return `${f(s)} – ${f(e)}`;
}

export const BASIS_LABEL: Record<string, string> = { po_date: "PO date", appointment_date: "Appointment date", grn_date: "GRN date" };
export const MEASURE_LABEL: Record<string, string> = { raised: "Raised", accepted: "Accepted", pending: "Pending", lost: "Lost" };
