// Pure UI logic, kept out of components so it can be unit-tested (Vitest).
import type { CauseSummary, ReviewAction, ReviewBody } from "./api";

/** Cause totals must equal the Week screen's lost value for the same filters. */
export function causeBalances(cause: Pick<CauseSummary, "total_lost_paise" | "by_owner" | "by_reason">, bridgeLostPaise: number) {
  const owners = cause.by_owner.reduce((s, g) => s + g.value_paise, 0);
  const reasons = cause.by_reason.reduce((s, g) => s + g.value_paise, 0);
  const ok = cause.total_lost_paise === bridgeLostPaise && owners === bridgeLostPaise && reasons === bridgeLostPaise;
  return { ok, difference: cause.total_lost_paise - bridgeLostPaise };
}

/** Split remark text around the verbatim evidence so it can be highlighted. */
export function highlight(text: string, evidence: string | null | undefined): { text: string; hit: boolean }[] {
  if (!evidence) return [{ text, hit: false }];
  const at = text.toLowerCase().indexOf(evidence.toLowerCase());
  if (at < 0) return [{ text, hit: false }];
  return [
    { text: text.slice(0, at), hit: false },
    { text: text.slice(at, at + evidence.length), hit: true },
    { text: text.slice(at + evidence.length), hit: false },
  ].filter((p) => p.text.length > 0);
}

/** Build and validate a review request. Throws on an invalid change. */
export function reviewPayload(action: ReviewAction, opts: { owner?: string; reason?: string; note?: string; owners?: string[]; reasons?: string[] } = {}): ReviewBody {
  const note = opts.note?.trim() || undefined;
  if (action === "change") {
    if (!opts.owner || !opts.reason) throw new Error("Choose an owner and a reason.");
    if (opts.owners && !opts.owners.includes(opts.owner)) throw new Error(`Unknown owner: ${opts.owner}`);
    if (opts.reasons && !opts.reasons.includes(opts.reason)) throw new Error(`Unknown reason: ${opts.reason}`);
    return { action, owner: opts.owner, reason: opts.reason, note };
  }
  return { action, note };
}

/** Keyboard shortcuts on the Review tab. */
export function shortcut(key: string): "confirm" | "mark_unknown" | "change" | "next" | "prev" | null {
  switch (key.toLowerCase()) {
    case "c": return "confirm";
    case "u": return "mark_unknown";
    case "e": return "change";
    case "j": case "arrowdown": return "next";
    case "k": case "arrowup": return "prev";
    default: return null;
  }
}

export function progressLabel(reviewed: number, total: number) {
  return `${reviewed} of ${total} reviewed`;
}

/** Percent with the count beside it, e.g. "62.8% (49 of 78)". */
export function pctCount(part: number, whole: number) {
  if (!whole) return `n/a (0 of 0)`;
  return `${((100 * part) / whole).toFixed(1)}% (${part} of ${whole})`;
}
