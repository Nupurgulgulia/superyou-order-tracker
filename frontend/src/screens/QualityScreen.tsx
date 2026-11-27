import { useEffect, useState } from "react";
import { api, DqIssue } from "../api";
import { Empty } from "../components/ui";

const SEV: Record<string, { cls: string; label: string }> = {
  error: { cls: "bg-status-lost-bg text-status-lost", label: "✕ Error" },
  warning: { cls: "bg-status-risk-bg text-status-risk", label: "⚠ Warning" },
  info: { cls: "bg-status-pending-bg text-status-pending", label: "ℹ Info" },
};

export function QualityScreen() {
  const [rows, setRows] = useState<DqIssue[] | null>(null);
  const [sev, setSev] = useState("");
  useEffect(() => { api.dq().then(setRows); }, []);
  const shown = (rows ?? []).filter((r) => !sev || r.severity === sev);
  const count = (s: string) => (rows ?? []).filter((r) => r.severity === s).length;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-heading text-3xl font-black uppercase tracking-tight">Data quality</h1>
        <p className="text-sm text-ink-muted">Every problem found while loading the workbook. Nothing is dropped without a line here.</p>
      </div>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Severity">
        {["", "error", "warning", "info"].map((s) => (
          <button key={s || "all"} role="radio" aria-checked={sev === s} onClick={() => setSev(s)}
            className={`rounded-pill px-3 py-1 text-xs font-semibold ${sev === s ? "bg-ink text-ink-inverse" : "border border-line bg-surface hover:bg-surface-alt"}`}>
            {s ? `${SEV[s].label} (${count(s)})` : `All (${rows?.length ?? 0})`}
          </button>
        ))}
      </div>
      <section className="card overflow-x-auto p-5">
        {!rows ? <p className="text-sm text-ink-muted">Loading…</p> : shown.length === 0 ? <Empty>No issues of this kind.</Empty> : (
          <table className="w-full min-w-[820px]">
            <thead><tr><th className="th">Severity</th><th className="th">Check</th><th className="th">Problem</th><th className="th">What the loader did</th><th className="th">PO</th><th className="th">Source</th></tr></thead>
            <tbody>{shown.map((r) => (
              <tr key={r.id}>
                <td className="td"><span className={`rounded-pill px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ${SEV[r.severity]?.cls}`}>{SEV[r.severity]?.label ?? r.severity}</span></td>
                <td className="td font-mono text-xs">{r.check_name}</td>
                <td className="td">{r.message}</td>
                <td className="td text-ink-muted">{r.action}</td>
                <td className="td whitespace-nowrap">{r.po_id ? <a className="linkish" href={`#/order/${encodeURIComponent(r.po_id)}`}>{r.po_id}</a> : "–"}</td>
                <td className="td text-xs text-ink-muted whitespace-nowrap">{r.src_sheet ?? "–"}{r.src_row ? ` · row ${r.src_row}` : ""}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </section>
    </div>
  );
}
