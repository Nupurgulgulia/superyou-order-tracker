import { ReactNode, useEffect, useRef } from "react";
import type { Trace } from "../api";

/** Outcome / status label. Always text plus a glyph, never colour alone. */
const OUTCOME: Record<string, { cls: string; glyph: string; label: string }> = {
  accepted: { cls: "bg-status-ok-bg text-status-ok", glyph: "✓", label: "Accepted" },
  "partly accepted": { cls: "bg-status-risk-bg text-status-risk", glyph: "◐", label: "Partly accepted" },
  lost: { cls: "bg-status-lost-bg text-status-lost", glyph: "✕", label: "Lost" },
  pending: { cls: "bg-status-pending-bg text-status-pending", glyph: "…", label: "Pending" },
  "on track": { cls: "bg-status-ok-bg text-status-ok", glyph: "→", label: "On track" },
  "at risk (late)": { cls: "bg-status-risk-bg text-status-risk", glyph: "⚠", label: "At risk (late)" },
  "at risk (short)": { cls: "bg-status-risk-bg text-status-risk", glyph: "⚠", label: "At risk (short)" },
};

/** Thresholds are placeholders until calibrated on real data: say so wherever flags show. */
export function CalibrationNote({ calibrated }: { calibrated: boolean }) {
  if (calibrated) return null;
  return <span className="text-xs text-ink-muted">Thresholds: default, not calibrated (set from real data later).</span>;
}

export function Tabs<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-1">
      {options.map(([v, l]) => (
        <button key={v} role="tab" aria-selected={value === v} onClick={() => onChange(v)}
          className={`rounded-pill px-4 py-1.5 text-sm font-semibold ${value === v ? "bg-ink text-ink-inverse" : "border border-line bg-surface hover:bg-surface-alt"}`}>
          {l}
        </button>
      ))}
    </div>
  );
}

export function FilterSelect({ label, value, onChange, options, all }: { label: string; value?: string; onChange: (v?: string) => void; options: [string, string][]; all: string }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-semibold text-ink-muted">
      {label}
      <select className="field min-w-[10rem]" value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">{all}</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

export function OutcomeLabel({ outcome }: { outcome: string }) {
  const o = OUTCOME[outcome] ?? { cls: "bg-status-neutral-bg text-status-neutral", glyph: "•", label: outcome };
  return (
    <span className={`inline-flex items-center gap-1 rounded-pill px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ${o.cls}`}>
      <span aria-hidden>{o.glyph}</span>{o.label}
    </span>
  );
}

export function MeasureDot({ measure }: { measure: string }) {
  const cls: Record<string, string> = { raised: "bg-ink", accepted: "bg-status-ok", pending: "bg-status-pending", lost: "bg-status-lost" };
  return <span aria-hidden className={`inline-block h-2.5 w-2.5 rounded-sm ${cls[measure]}`} />;
}

export function BalanceCheck({ ok, detail }: { ok: boolean; detail?: ReactNode }) {
  return (
    <p className={`inline-flex flex-wrap items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-semibold ${ok ? "bg-status-ok-bg text-status-ok" : "bg-status-lost-bg text-status-lost"}`} role="status">
      <span aria-hidden>{ok ? "✓" : "✕"}</span>
      Bridge balances: {ok ? "yes" : "no"}
      {detail && <span className="font-normal text-ink-muted">{detail}</span>}
    </p>
  );
}

export function SourceTrail({ t }: { t: Trace }) {
  return (
    <span className="text-xs text-ink-muted whitespace-nowrap" title={`${t.src_file}, sheet "${t.src_sheet}", row ${t.src_row}`}>
      {t.src_sheet} · row {t.src_row}
    </span>
  );
}

export function Panel({ title, onClose, children }: { title: ReactNode; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/40" onClick={onClose}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : "Details"}
        className="h-full w-full max-w-3xl overflow-y-auto bg-surface p-6 shadow-xl outline-none" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>{title}</div>
          <button className="btn" onClick={onClose}>Close <span aria-hidden>✕</span></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-lg bg-surface-alt px-4 py-6 text-center text-sm text-ink-muted">{children}</p>;
}
