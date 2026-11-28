import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, Basis, Bridge, Filters, Group, Measure, Meta, WarehouseBasis } from "../api";
import { BehindPanel } from "../components/BehindPanel";
import { BalanceCheck, CalibrationNote, MeasureDot } from "../components/ui";
import { BASIS_LABEL, MEASURE_LABEL, pct, rupees, weekLabel } from "../format";

const MEASURES: Measure[] = ["raised", "accepted", "pending", "lost"];
const HEADLINE: Record<Measure, { title: string; hint: string }> = {
  raised: { title: "PO value raised", hint: "Ordered by buyers" },
  accepted: { title: "Accepted value", hint: "On GRNs" },
  pending: { title: "Pending value", hint: "Still inside its window" },
  lost: { title: "Lost value", hint: "Closed and not accepted" },
};
const CHART_FILL: Record<string, string> = { accepted: "var(--status-on-track)", pending: "var(--status-pending)", lost: "var(--status-lost)" };

export function WeekScreen({ meta }: { meta: Meta }) {
  const [filters, setFilters] = useState<Filters>({ basis: meta.default_basis, warehouse_basis: "dispatch" });
  const [bridge, setBridge] = useState<Bridge | null>(null);
  const [behind, setBehind] = useState<{ measure: Measure; filters: Filters } | null>(null);
  const [groupBy, setGroupBy] = useState<"by_week" | "by_channel" | "by_warehouse">("by_week");

  useEffect(() => { api.bridge(filters).then(setBridge); }, [filters]);
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  const weeks = meta.weeks[filters.basis] ?? [];
  const t = bridge?.totals;
  const closedValue = t ? t.accepted + t.lost : 0;

  const chartData = useMemo(() => (bridge?.by_week ?? []).map((w) => ({
    key: w.key, label: weekLabel(w.key), accepted: w.accepted / 100, pending: w.pending / 100, lost: w.lost / 100,
  })), [bridge]);

  const open = (measure: Measure, extra: Partial<Filters> = {}) => setBehind({ measure, filters: { ...filters, ...extra } });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl font-black uppercase tracking-tight">Week view</h1>
          <p className="text-sm text-ink-muted">Where PO value went: raised, accepted, pending and lost.</p>
        </div>
        <fieldset className="flex flex-wrap items-end gap-3">
          <legend className="sr-only">Filters</legend>
          <div role="radiogroup" aria-label="Week basis" className="flex rounded-pill border border-line bg-surface p-1">
            {meta.bases.map((b) => (
              <button key={b} role="radio" aria-checked={filters.basis === b} onClick={() => set({ basis: b as Basis, week: undefined })}
                className={`rounded-pill px-3 py-1 text-xs font-semibold ${filters.basis === b ? "bg-ink text-ink-inverse" : "text-ink hover:bg-surface-alt"}`}>
                Week by {BASIS_LABEL[b]}
              </button>
            ))}
          </div>
          <Select label="Week" value={filters.week} onChange={(week) => set({ week })} options={weeks.map((w) => [w, weekLabel(w)])} all="All weeks" />
          <Select label="Channel" value={filters.channel} onChange={(channel) => set({ channel })} options={meta.channels.map((c) => [c, c])} all="All channels" />
          <div role="radiogroup" aria-label="Warehouse meaning" className="flex rounded-pill border border-line bg-surface p-1">
            {([["dispatch", "SuperYou dispatching warehouse"], ["buyer", "Buyer warehouse"]] as [WarehouseBasis, string][]).map(([v, l]) => (
              <button key={v} role="radio" aria-checked={filters.warehouse_basis === v} onClick={() => set({ warehouse_basis: v, warehouse: undefined })}
                className={`rounded-pill px-3 py-1 text-xs font-semibold ${filters.warehouse_basis === v ? "bg-ink text-ink-inverse" : "text-ink hover:bg-surface-alt"}`}>
                {l}
              </button>
            ))}
          </div>
          <Select label={filters.warehouse_basis === "buyer" ? "Buyer warehouse" : "SuperYou warehouse"} value={filters.warehouse} onChange={(warehouse) => set({ warehouse })}
            options={(filters.warehouse_basis === "buyer" ? meta.buyer_warehouses : meta.warehouses).map((w) => [w, w])} all="All warehouses" />
        </fieldset>
      </div>

      {t && (
        <>
          <section aria-label="Headline figures" className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {MEASURES.map((m) => (
              <button key={m} onClick={() => open(m)}
                className={`card group p-5 text-left transition hover:border-ink ${m === "lost" ? "border-t-4 border-t-status-lost" : m === "raised" ? "border-t-4 border-t-brand-primary" : ""}`}>
                <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-ink-muted"><MeasureDot measure={m} />{HEADLINE[m].title}</span>
                <span className="mt-2 block font-heading text-2xl font-extrabold num xl:text-3xl">{rupees(t[m])}</span>
                <span className="mt-1 block text-xs text-ink-muted">
                  {m === "raised" ? `${t.po_count} POs · ${t.line_count} lines` : m === "pending" ? `${pct(t[m], t.raised)} of raised · ${HEADLINE[m].hint}` : `${pct(t[m], closedValue)} of closed value · ${HEADLINE[m].hint}`}
                </span>
                <span className="mt-3 block text-xs font-semibold text-brand-strong group-hover:underline">See POs behind this →</span>
              </button>
            ))}
          </section>
          <BalanceCheck ok={bridge!.balances} detail={`Raised ${rupees(t.raised)} = Accepted ${rupees(t.accepted)} + Pending ${rupees(t.pending)} + Lost ${rupees(t.lost)}, checked on every line and every row below.`} />

          <a href="#/risk" className="card flex flex-wrap items-center justify-between gap-3 border-l-4 border-l-status-risk p-4 hover:border-ink">
            <span>
              <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-status-risk"><span aria-hidden>⚠</span>Value at risk today</span>
              <span className="mt-1 block font-heading text-2xl font-extrabold num">{rupees(bridge!.value_at_risk.value_paise)}</span>
              <span className="block text-xs text-ink-muted">
                Pending value on {bridge!.value_at_risk.lines} open line{bridge!.value_at_risk.lines === 1 ? "" : "s"} across {bridge!.value_at_risk.pos} POs with at least one risk flag, same filters as above.
              </span>
              <CalibrationNote calibrated={meta.risk_calibrated} />
            </span>
            <span className="text-sm font-semibold text-brand-strong">Needs action today: open the At risk list →</span>
          </a>

          <section className="card p-5">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="section-title">Weekly trend</h2>
              <p className="text-xs text-ink-muted">Bars stack to raised value. Select a bar to filter to that week.</p>
            </div>
            <div className="h-72" role="img" aria-label="Stacked bar chart of accepted, pending and lost value by week. The table below has the same figures.">
              <ResponsiveContainer>
                <BarChart data={chartData} onClick={(e) => { const k = (e?.activePayload?.[0]?.payload as { key?: string })?.key; if (k) set({ week: k }); }}>
                  <CartesianGrid vertical={false} stroke="var(--line)" />
                  <XAxis dataKey="label" tick={{ fontSize: 12, fill: "var(--ink-muted)" }} />
                  <YAxis tickFormatter={(v) => `₹${(v / 100000).toFixed(1)}L`} tick={{ fontSize: 12, fill: "var(--ink-muted)" }} width={60} />
                  <Tooltip formatter={(v: number, n: string) => [rupees(Math.round(v * 100)), MEASURE_LABEL[n]]} cursor={{ fill: "var(--surface-alt)" }} />
                  <Legend formatter={(v: string) => <span className="text-xs text-ink">{MEASURE_LABEL[v]}</span>} />
                  {(["accepted", "pending", "lost"] as const).map((m) => <Bar key={m} dataKey={m} stackId="v" fill={CHART_FILL[m]} cursor="pointer" />)}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="card overflow-x-auto p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="section-title">Bridge by {groupBy === "by_week" ? "week" : groupBy === "by_channel" ? "channel" : "warehouse"}</h2>
              <div role="tablist" aria-label="Group by" className="flex gap-1">
                {(["by_week", "by_channel", "by_warehouse"] as const).map((g) => (
                  <button key={g} role="tab" aria-selected={groupBy === g} onClick={() => setGroupBy(g)}
                    className={`rounded-pill px-3 py-1 text-xs font-semibold ${groupBy === g ? "bg-ink text-ink-inverse" : "border border-line hover:bg-surface-alt"}`}>
                    {g === "by_week" ? "Week" : g === "by_channel" ? "Channel" : "Warehouse"}
                  </button>
                ))}
              </div>
            </div>
            <BridgeTable rows={bridge![groupBy]} total={t} groupBy={groupBy} whLabel={filters.warehouse_basis === "buyer" ? "Buyer warehouse" : "SuperYou warehouse"} onOpen={(m, key) => open(m, groupBy === "by_week" ? { week: key } : groupBy === "by_channel" ? { channel: key } : { warehouse: key })} />
          </section>
        </>
      )}
      {behind && <BehindPanel measure={behind.measure} filters={behind.filters} onClose={() => setBehind(null)} />}
    </div>
  );
}

function BridgeTable({ rows, total, groupBy, whLabel, onOpen }: { rows: Group[]; total: Bridge["totals"]; groupBy: string; whLabel: string; onOpen: (m: Measure, key: string) => void }) {
  return (
    <table className="w-full min-w-[720px]">
      <thead>
        <tr>
          <th className="th">{groupBy === "by_week" ? "Week (Mon–Sun, IST)" : groupBy === "by_channel" ? "Channel" : whLabel}</th>
          {MEASURES.map((m) => <th key={m} className="th text-right"><span className="inline-flex items-center gap-1.5"><MeasureDot measure={m} />{MEASURE_LABEL[m]}</span></th>)}
          <th className="th text-right">Lost % of closed</th>
          <th className="th">Balances</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="hover:bg-surface-alt">
            <td className="td font-medium">{groupBy === "by_week" ? weekLabel(r.key) : r.key}</td>
            {MEASURES.map((m) => (
              <td key={m} className="td text-right num">
                <button className="linkish" onClick={() => onOpen(m, r.key)} aria-label={`${MEASURE_LABEL[m]} ${rupees(r[m])}, show POs`}>{rupees(r[m])}</button>
              </td>
            ))}
            <td className="td text-right num">{pct(r.lost, r.accepted + r.lost)}</td>
            <td className="td">{r.balances ? "✓ Yes" : "✕ No"}</td>
          </tr>
        ))}
        <tr className="font-semibold">
          <td className="td">Total</td>
          {MEASURES.map((m) => <td key={m} className="td text-right num">{rupees(total[m])}</td>)}
          <td className="td text-right num">{pct(total.lost, total.accepted + total.lost)}</td>
          <td className="td">{total.balances ? "✓ Yes" : "✕ No"}</td>
        </tr>
      </tbody>
    </table>
  );
}

function Select({ label, value, onChange, options, all }: { label: string; value?: string; onChange: (v?: string) => void; options: [string, string][]; all: string }) {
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
