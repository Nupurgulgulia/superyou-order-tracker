import { useEffect, useState } from "react";
import { api, Filters, Meta, RiskList } from "../api";
import { CalibrationNote, Empty, FilterSelect, OutcomeLabel, SourceTrail } from "../components/ui";
import { date, rupees } from "../format";

type RiskFilters = Filters & { rule?: string; label?: string };

export function RiskScreen({ meta }: { meta: Meta }) {
  const [f, setF] = useState<RiskFilters>({ basis: meta.default_basis });
  const [data, setData] = useState<RiskList | null>(null);
  useEffect(() => { api.risk(f).then(setData); }, [f]);
  const set = (p: Partial<RiskFilters>) => setF((x) => ({ ...x, ...p }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-heading text-3xl font-black uppercase tracking-tight">At risk</h1>
        <p className="text-sm text-ink-muted">Open lines likely to arrive late or short, before their appointment date. Largest value first, then soonest appointment.</p>
      </div>

      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="sr-only">Filters</legend>
        <FilterSelect label="Flag" value={f.label} onChange={(label) => set({ label })} options={[["At risk: late", "At risk: late"], ["At risk: short", "At risk: short"]]} all="Late and short" />
        <FilterSelect label="Rule" value={f.rule} onChange={(rule) => set({ rule })} options={(data?.rules ?? []).map((r) => [r.id, r.id.replace(/_/g, " ")])} all="All rules" />
        <FilterSelect label="Buyer" value={f.buyer} onChange={(buyer) => set({ buyer })} options={meta.buyers.map((b) => [b, b])} all="All buyers" />
        <FilterSelect label="Channel" value={f.channel} onChange={(channel) => set({ channel })} options={meta.channels.map((c) => [c, c])} all="All channels" />
        <FilterSelect label="Warehouse" value={f.warehouse} onChange={(warehouse) => set({ warehouse })} options={meta.warehouses.map((w) => [w, w])} all="All warehouses" />
      </fieldset>

      {!data ? <p className="text-sm text-ink-muted">Loading…</p> : (
        <>
          <section className="card flex flex-wrap items-center justify-between gap-4 border-l-4 border-l-status-risk p-5">
            <div>
              <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-status-risk"><span aria-hidden>⚠</span>Value at risk today</p>
              <p className="font-heading text-3xl font-extrabold num">{rupees(data.value_at_risk_paise)}</p>
              <p className="text-xs text-ink-muted">{data.lines} open lines across {data.pos} POs. Value at risk is each line's pending value, counted once.</p>
            </div>
            <CalibrationNote calibrated={data.calibrated} />
          </section>

          <section className="card overflow-x-auto p-5">
            <h2 className="section-title mb-3">Needs action</h2>
            {data.items.length === 0 ? <Empty>No open lines are flagged for these filters.</Empty> : (
              <table className="w-full min-w-[900px]">
                <thead><tr>
                  <th className="th">PO / SKU</th><th className="th">Status</th><th className="th">Why</th><th className="th">Buyer</th>
                  <th className="th">Warehouse</th><th className="th">Appointment</th><th className="th text-right">Value at risk</th><th className="th">Source</th>
                </tr></thead>
                <tbody>{data.items.map((i) => (
                  <tr key={i.po_line_id} className="hover:bg-surface-alt">
                    <td className="td whitespace-nowrap"><a className="linkish font-semibold" href={`#/order/${encodeURIComponent(i.po_id)}`}>{i.po_id}</a><div className="text-xs text-ink-muted">{i.sku} · {i.sku_name}</div></td>
                    <td className="td"><OutcomeLabel outcome={i.status_label} /></td>
                    <td className="td"><ul className="space-y-1">{i.flags.map((fl) => (
                      <li key={fl.id} className="text-sm"><span className="font-semibold">{fl.label.replace("At risk: ", "")}:</span> {fl.evidence} <span className="text-xs text-ink-muted">({fl.rule_id})</span></li>
                    ))}</ul></td>
                    <td className="td">{i.buyer}</td>
                    <td className="td">{i.warehouse}</td>
                    <td className="td whitespace-nowrap">{date(i.appointment_date)}{i.days_to_appointment != null && <div className="text-xs text-ink-muted">{i.days_to_appointment >= 0 ? `in ${i.days_to_appointment} days` : `${-i.days_to_appointment} days ago`}</div>}</td>
                    <td className="td text-right font-semibold num">{rupees(i.value_at_risk_paise)}</td>
                    <td className="td"><SourceTrail t={i} /></td>
                  </tr>
                ))}</tbody>
              </table>
            )}
          </section>

          <section className="card p-5">
            <h2 className="section-title mb-3">Rules in use</h2>
            <ul className="grid gap-2 text-sm md:grid-cols-2">{data.rules.map((r) => (
              <li key={r.id} className="rounded-lg bg-surface-alt p-3">
                <p className="font-semibold">{r.id.replace(/_/g, " ")} → {r.label}</p>
                <p className="text-ink-muted">{r.description}</p>
                {Object.keys(r.thresholds).length > 0 && (
                  <p className="text-xs text-ink-muted">Thresholds{data.calibrated ? "" : " (default, not calibrated)"}: {Object.entries(r.thresholds).map(([k, v]) => `${k.replace(/_/g, " ")} = ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join("; ")}</p>
                )}
              </li>
            ))}</ul>
            {data.skipped.length > 0 && (
              <div className="mt-3 text-sm">
                <p className="font-semibold">Checks skipped (logged, not silent)</p>
                <ul className="list-disc pl-5 text-ink-muted">{data.skipped.map((s, k) => <li key={k}>{s.rule_id}: {s.message} ({s.lines} line{s.lines > 1 ? "s" : ""})</li>)}</ul>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
