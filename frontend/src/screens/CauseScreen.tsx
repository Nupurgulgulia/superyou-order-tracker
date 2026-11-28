import { useCallback, useEffect, useMemo, useState } from "react";
import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Accuracy, api, CauseComponent, CauseGroup, CauseSummary, ClassMetric, Filters, Meta, ReviewAction, ReviewQueue, Taxonomy } from "../api";
import { Empty, FilterSelect, Panel, SourceTrail, Tabs } from "../components/ui";
import { BASIS_LABEL, rupees, weekLabel } from "../format";
import { causeBalances, highlight, pctCount, progressLabel, reviewPayload, shortcut } from "../logic";

type Tab = "overview" | "review" | "accuracy";
const pct = (x: number | null | undefined) => (x == null ? "n/a" : `${(100 * x).toFixed(1)}%`);

export function CauseScreen({ meta }: { meta: Meta }) {
  const [tab, setTab] = useState<Tab>("overview");
  const [tax, setTax] = useState<Taxonomy | null>(null);
  useEffect(() => { api.taxonomy().then(setTax); }, []);
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl font-black uppercase tracking-tight">Cause view</h1>
          <p className="text-sm text-ink-muted">Which owner and which reason explain each rupee of lost value. Fix the largest first.</p>
          <p className="text-xs text-ink-muted">Owner and reason lists are a {tax?.status ?? "PROPOSAL"} pending SuperYou's confirmation. Rupee values come from rules; taggers only choose owner and reason.</p>
        </div>
        <Tabs label="Cause view sections" value={tab} onChange={setTab} options={[["overview", "Lost value by cause"], ["review", "Review"], ["accuracy", "Accuracy"]]} />
      </div>
      {tab === "overview" && <Overview meta={meta} />}
      {tab === "review" && tax && <Review tax={tax} />}
      {tab === "accuracy" && <AccuracyPanel />}
    </div>
  );
}

/* ------------------------------------------------------------------ overview */

function Overview({ meta }: { meta: Meta }) {
  const [f, setF] = useState<Filters>({ basis: meta.default_basis });
  const [data, setData] = useState<CauseSummary | null>(null);
  const [drill, setDrill] = useState<{ owner?: string; reason?: string } | null>(null);
  useEffect(() => { api.cause(f).then(setData); }, [f]);
  const set = (p: Partial<Filters>) => setF((x) => ({ ...x, ...p }));
  const check = data ? causeBalances(data, data.bridge_lost_paise) : null;

  return (
    <>
      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="sr-only">Filters</legend>
        <FilterSelect label={`Week (by ${BASIS_LABEL[f.basis]})`} value={f.week} onChange={(week) => set({ week })} options={(meta.weeks[f.basis] ?? []).map((w) => [w, weekLabel(w)])} all="All weeks" />
        <FilterSelect label="Channel" value={f.channel} onChange={(channel) => set({ channel })} options={meta.channels.map((c) => [c, c])} all="All channels" />
        <FilterSelect label="Warehouse" value={f.warehouse} onChange={(warehouse) => set({ warehouse })} options={meta.warehouses.map((w) => [w, w])} all="All warehouses" />
        <FilterSelect label="Buyer" value={f.buyer} onChange={(buyer) => set({ buyer })} options={meta.buyers.map((b) => [b, b])} all="All buyers" />
      </fieldset>
      {!data ? <p className="text-sm text-ink-muted">Loading…</p> : (
        <>
          <section className="grid grid-cols-1 gap-4 md:grid-cols-3" aria-label="Headline figures">
            <button className="card border-t-4 border-t-status-lost p-5 text-left hover:border-ink" onClick={() => setDrill({})}>
              <span className="text-xs font-bold uppercase tracking-wider text-ink-muted">Lost value explained</span>
              <span className="mt-1 block font-heading text-2xl font-extrabold num">{rupees(data.total_lost_paise)}</span>
              <span className="text-xs text-ink-muted">{data.components} loss components · see all →</span>
            </button>
            <div className="card p-5">
              <span className="text-xs font-bold uppercase tracking-wider text-ink-muted">Tagged unknown</span>
              <span className="mt-1 block font-heading text-2xl font-extrabold num">{pct(data.unknown_share)}</span>
              <span className="text-xs text-ink-muted">{rupees(data.unknown_paise)} has an unknown owner or reason (coverage {pct(1 - data.unknown_share)})</span>
            </div>
            <div className="card p-5">
              <span className="text-xs font-bold uppercase tracking-wider text-ink-muted">Awaiting review</span>
              <span className="mt-1 block font-heading text-2xl font-extrabold num">{pct(data.awaiting_review_share)}</span>
              <span className="text-xs text-ink-muted">{rupees(data.awaiting_review_paise)} of lost value is waiting for a human check</span>
            </div>
          </section>
          <p className={`inline-flex flex-wrap items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-semibold ${check!.ok ? "bg-status-ok-bg text-status-ok" : "bg-status-lost-bg text-status-lost"}`} role="status">
            <span aria-hidden>{check!.ok ? "✓" : "✕"}</span>Cause totals balance: {check!.ok ? "yes" : "no"}
            <span className="font-normal text-ink-muted">Sum of causes {rupees(data.total_lost_paise)} vs Week screen lost value {rupees(data.bridge_lost_paise)} for the same filters.</span>
          </p>

          <div className="grid gap-6 xl:grid-cols-2">
            <Pareto title="Lost value by owner" groups={data.by_owner} onPick={(owner) => setDrill({ owner })} />
            <Pareto title="Lost value by reason" groups={data.by_reason} onPick={(reason) => setDrill({ reason })} />
          </div>

          <section className="card overflow-x-auto p-5">
            <h2 className="section-title mb-3">Owner by reason (rupees)</h2>
            <Matrix data={data} onPick={(owner, reason) => setDrill({ owner, reason })} />
          </section>
        </>
      )}
      {drill && <ComponentsPanel filters={f} owner={drill.owner} reason={drill.reason} onClose={() => setDrill(null)} />}
    </>
  );
}

function Pareto({ title, groups, onPick }: { title: string; groups: CauseGroup[]; onPick: (key: string) => void }) {
  const chart = groups.map((g) => ({ key: g.key, value: g.value_paise / 100, cumulative: Math.round(g.cumulative_share * 1000) / 10 }));
  return (
    <section className="card p-5">
      <h2 className="section-title mb-1">{title}</h2>
      <p className="mb-2 text-xs text-ink-muted">Largest first. The line is the cumulative share of lost value. Select a bar or row to see the components.</p>
      <div className="h-56" role="img" aria-label={`${title}: Pareto chart. The table below has the same figures.`}>
        <ResponsiveContainer>
          <ComposedChart data={chart} margin={{ top: 8, right: 8, bottom: 8, left: 8 }} onClick={(e) => { const k = (e?.activePayload?.[0]?.payload as { key?: string })?.key; if (k) onPick(k); }}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis dataKey="key" tick={{ fontSize: 10, fill: "var(--ink-muted)" }} interval={0} angle={-20} textAnchor="end" height={60}
              tickFormatter={(v: string) => (v.length > 16 ? `${v.slice(0, 15)}…` : v)} />
            <YAxis yAxisId="v" tickFormatter={(v) => `₹${(v / 100000).toFixed(1)}L`} tick={{ fontSize: 11, fill: "var(--ink-muted)" }} width={55} />
            <YAxis yAxisId="c" orientation="right" domain={[0, 100]} tickFormatter={(v) => `${v}%`} tick={{ fontSize: 11, fill: "var(--ink-muted)" }} width={40} />
            <Tooltip formatter={(v: number, n: string) => (n === "cumulative" ? [`${v}%`, "Cumulative share"] : [rupees(Math.round(v * 100)), "Lost value"])} />
            <Bar yAxisId="v" dataKey="value" fill="var(--status-lost)" cursor="pointer" isAnimationActive={false} />
            <Line yAxisId="c" dataKey="cumulative" stroke="var(--ink)" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <table className="mt-2 w-full">
        <thead><tr><th className="th">{title.endsWith("owner") ? "Owner" : "Reason"}</th><th className="th text-right">Lost value</th><th className="th text-right">Share</th><th className="th text-right">Cumulative</th><th className="th text-right">Components</th></tr></thead>
        <tbody>{groups.map((g) => (
          <tr key={g.key} className="hover:bg-surface-alt">
            <td className="td"><button className="linkish" onClick={() => onPick(g.key)}>{g.key}</button></td>
            <td className="td text-right num">{rupees(g.value_paise)}</td>
            <td className="td text-right num">{pct(g.share)}</td>
            <td className="td text-right num">{pct(g.cumulative_share)}</td>
            <td className="td text-right num">{g.count}</td>
          </tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function Matrix({ data, onPick }: { data: CauseSummary; onPick: (owner: string, reason: string) => void }) {
  const cell = useMemo(() => {
    const m = new Map<string, number>();
    data.matrix.cells.forEach((c) => m.set(`${c.owner}||${c.reason}`, c.value_paise));
    return m;
  }, [data]);
  return (
    <table className="w-full min-w-[900px]">
      <caption className="sr-only">Lost value in rupees by owner (rows) and reason (columns)</caption>
      <thead><tr><th className="th" scope="col">Owner \ Reason</th>{data.matrix.reasons.map((r) => <th key={r} className="th text-right" scope="col">{r}</th>)}<th className="th text-right" scope="col">Total</th></tr></thead>
      <tbody>{data.matrix.owners.map((o) => (
        <tr key={o}>
          <th className="td text-left font-semibold" scope="row">{o}</th>
          {data.matrix.reasons.map((r) => {
            const v = cell.get(`${o}||${r}`) ?? 0;
            return <td key={r} className="td text-right num">{v ? <button className="linkish" onClick={() => onPick(o, r)}>{rupees(v)}</button> : <span className="text-ink-muted">–</span>}</td>;
          })}
          <td className="td text-right font-semibold num">{rupees(data.by_owner.find((g) => g.key === o)?.value_paise ?? 0)}</td>
        </tr>
      ))}</tbody>
    </table>
  );
}

function ComponentsPanel({ filters, owner, reason, onClose }: { filters: Filters; owner?: string; reason?: string; onClose: () => void }) {
  const [rows, setRows] = useState<{ total_paise: number; components: CauseComponent[] } | null>(null);
  useEffect(() => { api.causeComponents({ ...filters, owner, reason }).then(setRows); }, [filters, owner, reason]);
  const title = [owner && `owner: ${owner}`, reason && `reason: ${reason}`].filter(Boolean).join(" · ") || "all causes";
  return (
    <Panel onClose={onClose} title={<div><h2 className="font-heading text-xl font-extrabold">Loss components, {title}</h2>
      <p className="text-sm text-ink-muted">{rows ? `${rupees(rows.total_paise)} across ${rows.components.length} components` : "Loading…"}</p></div>}>
      {rows && (rows.components.length === 0 ? <Empty>No components for this selection.</Empty> : (
        <ul className="space-y-3">{rows.components.map((c) => (
          <li key={c.component_id} className="rounded-lg border border-line p-3 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span><a className="linkish font-semibold" href={`#/order/${encodeURIComponent(c.po_id)}`} onClick={onClose}>{c.po_id}</a> · {c.sku} · {c.kind_label}{c.source_code ? ` (code ${c.source_code})` : ""}</span>
              <strong className="num">{rupees(c.value_paise)}</strong>
            </div>
            <p>Owner <strong>{c.owner}</strong>, reason <strong>{c.reason}</strong> · {c.tagger ?? "untagged"}{c.confidence != null ? ` · confidence ${c.confidence.toFixed(2)}` : ""}
              {c.status === "needs_review" && <span className="ml-1 text-status-risk">⚠ needs review</span>}{c.status === "reviewed" && <span className="ml-1 text-status-ok">✓ reviewed</span>}</p>
            {c.evidence_text && <p className="text-ink-muted">Evidence: “{c.evidence_text}”</p>}
            <SourceTrail t={c} />
          </li>
        ))}</ul>
      ))}
    </Panel>
  );
}

/* ------------------------------------------------------------------ review */

function Review({ tax }: { tax: Taxonomy }) {
  const [q, setQ] = useState<ReviewQueue | null>(null);
  const [i, setI] = useState(0);
  const [owner, setOwner] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => api.reviewQueue().then((d) => { setQ(d); setI((x) => Math.min(x, Math.max(0, d.items.length - 1))); }), []);
  useEffect(() => { load(); }, [load]);
  const item = q?.items[i];
  useEffect(() => { if (item) { setOwner(item.owner); setReason(item.reason); setNote(""); } }, [item]);

  const act = useCallback(async (action: ReviewAction) => {
    if (!item || q?.read_only) return;
    try {
      const body = reviewPayload(action, { owner, reason, note, owners: tax.owners, reasons: tax.reasons });
      await api.review(item.tag_id, body);
      setMsg(`${action === "confirm" ? "Confirmed" : action === "change" ? "Changed" : "Marked unknown"}: ${item.po_id} ${item.sku}`);
      await load();
    } catch (e) { setMsg(String(e)); }
  }, [item, q, owner, reason, note, tax, load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      const s = shortcut(e.key);
      if (!s || !q) return;
      e.preventDefault();
      if (s === "next") setI((x) => Math.min(x + 1, q.items.length - 1));
      else if (s === "prev") setI((x) => Math.max(x - 1, 0));
      else act(s);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [q, act]);

  if (!q) return <p className="text-sm text-ink-muted">Loading…</p>;
  return (
    <div className="space-y-4">
      <section className="card flex flex-wrap items-center justify-between gap-4 p-5">
        <div>
          <p className="font-heading text-2xl font-extrabold" role="status">{progressLabel(q.reviewed, q.total)}</p>
          <p className="text-sm text-ink-muted"><strong className="num text-ink">{rupees(q.waiting_paise)}</strong> of lost value is waiting for review. Largest first.</p>
        </div>
        <p className="text-xs text-ink-muted">Keys: <kbd>C</kbd> confirm · <kbd>E</kbd> save change · <kbd>U</kbd> mark unknown · <kbd>J</kbd>/<kbd>K</kbd> next / previous</p>
      </section>
      {q.read_only && <p className="rounded-lg bg-status-risk-bg p-3 text-sm font-semibold text-status-risk" role="note">⚠ Review is disabled on the hosted demo. Run the app locally to review tags.</p>}
      {msg && <p className="text-sm text-ink-muted" role="status">{msg}</p>}
      {!item ? <Empty>Nothing is waiting for review.</Empty> : (
        <section className="card space-y-4 p-5" aria-label="Item to review">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-sm text-ink-muted">Item {i + 1} of {q.items.length} waiting</p>
            <p className="font-heading text-xl font-extrabold num">{rupees(item.value_paise)}</p>
          </div>
          <p><a className="linkish font-semibold" href={`#/order/${encodeURIComponent(item.po_id)}`}>{item.po_id}</a> · {item.sku} {item.sku_name} · {item.buyer}</p>
          <p className="text-sm">{item.kind_label}{item.source_code ? ` · buyer code ${item.source_code}` : ""} · ordered {item.qty_ordered}, dispatched {item.qty_dispatched ?? "unknown"}, rejected {item.qty_rejected}</p>
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-ink-muted">Remarks</p>
            {item.remarks.length === 0 ? <p className="text-sm text-ink-muted">No remarks for this line.</p> : (
              <ul className="mt-1 space-y-1">{item.remarks.map((r, k) => (
                <li key={k} className="border-l-4 border-brand-accent pl-3 text-sm">
                  {highlight(r.text, item.evidence_text).map((part, n) => part.hit
                    ? <mark key={n} className="rounded bg-status-risk-bg px-0.5 font-semibold text-ink">{part.text}</mark>
                    : <span key={n}>{part.text}</span>)}
                  <span className="ml-2 text-xs text-ink-muted">{r.src_sheet} · row {r.src_row}</span>
                </li>
              ))}</ul>
            )}
          </div>
          <p className="text-sm">Current tag: owner <strong>{item.owner}</strong>, reason <strong>{item.reason}</strong> · {item.tagger} · confidence {item.confidence?.toFixed(2)}
            {item.evidence_text && <span className="block text-ink-muted">Evidence: “{item.evidence_text}”{item.evidence_text && item.remarks.some((r) => highlight(r.text, item.evidence_text).some((p) => p.hit)) ? " (highlighted)" : ""}</span>}</p>
          <div className="flex flex-wrap items-end gap-3">
            <FilterSelect label="Owner" value={owner} onChange={(v) => setOwner(v ?? "")} options={tax.owners.map((o) => [o, o])} all="Choose owner" />
            <FilterSelect label="Reason" value={reason} onChange={(v) => setReason(v ?? "")} options={tax.reasons.map((r) => [r, r])} all="Choose reason" />
            <label className="flex flex-1 flex-col gap-1 text-xs font-semibold text-ink-muted">Note (optional)
              <input className="field" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why you decided this" />
            </label>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={q.read_only} onClick={() => act("confirm")}>✓ Confirm tag (C)</button>
            <button className="btn" disabled={q.read_only} onClick={() => act("change")}>Save change (E)</button>
            <button className="btn" disabled={q.read_only} onClick={() => act("mark_unknown")}>Mark unknown (U)</button>
            <button className="btn" onClick={() => setI((x) => Math.max(x - 1, 0))} disabled={i === 0}>← Previous (K)</button>
            <button className="btn" onClick={() => setI((x) => Math.min(x + 1, q.items.length - 1))} disabled={i >= q.items.length - 1}>Next (J) →</button>
          </div>
        </section>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ accuracy */

function AccuracyPanel() {
  const [a, setA] = useState<Accuracy | null>(null);
  useEffect(() => { api.accuracy().then(setA); }, []);
  if (!a) return <p className="text-sm text-ink-muted">Loading…</p>;
  if (!a.available) return <Empty>{a.message}</Empty>;
  return (
    <div className="space-y-6">
      {a.synthetic && (
        <p className="rounded-lg border-2 border-status-risk bg-status-risk-bg p-3 text-sm font-semibold text-status-risk" role="note">
          ⚠ Accuracy measured on synthetic data with invented remarks. This is not evidence of real accuracy.
        </p>
      )}
      <ul className="space-y-1 text-sm text-ink-muted">{a.warnings.filter((w) => !w.startsWith("Accuracy measured on synthetic")).map((w, k) => <li key={k}>⚠ {w}</li>)}</ul>
      <p className="text-xs text-ink-muted">Sample: {a.source}{a.precomputed ? " (report computed when the demo was built)" : ""} · remarks: {a.remarks_mode ?? "n/a"} · no accuracy target is set; this reports what was measured.</p>
      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Accuracy (owner and reason)" value={pctCount(a.correct, a.n)} />
        <Stat label="Rupee-weighted accuracy" value={pct(a.rupee_weighted_accuracy)} sub={`${rupees(a.value_correct_paise)} of ${rupees(a.value_paise)}`} />
        <Stat label="Coverage" value={pct(a.coverage.share_of_value)} sub={`${a.coverage.count} of ${a.components} components; ${a.coverage.definition}`} />
        <Stat label="Review rate" value={pct(a.review_rate.share_of_count)} sub={`${a.review_rate.count} components, ${pct(a.review_rate.share_of_value)} of lost rupees`} />
        <Stat label="Owner right" value={pctCount(a.owner_correct, a.n)} />
        <Stat label="Reason right" value={pctCount(a.reason_correct, a.n)} />
      </section>
      <section className="card overflow-x-auto p-5">
        <h2 className="section-title mb-3">Accuracy by method</h2>
        <table className="w-full"><thead><tr><th className="th">Method</th><th className="th text-right">Accuracy</th><th className="th text-right">Components</th></tr></thead>
          <tbody>{a.by_method.map((m) => <tr key={m.method}><td className="td">{m.method}</td><td className="td text-right num">{pctCount(m.correct, m.n)}</td><td className="td text-right num">{m.n}{m.small ? " (fewer than 5)" : ""}</td></tr>)}</tbody></table>
      </section>
      <div className="grid gap-6 xl:grid-cols-2">
        <ClassTable title="By owner" rows={a.per_owner} />
        <ClassTable title="By reason" rows={a.per_reason} />
      </div>
      <Confusion title="Owner confusion matrix" data={a.confusion_owner} />
      <Confusion title="Reason confusion matrix" data={a.confusion_reason} />
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return <div className="card p-4"><p className="text-xs font-bold uppercase tracking-wider text-ink-muted">{label}</p><p className="mt-1 font-heading text-xl font-extrabold num">{value}</p>{sub && <p className="text-xs text-ink-muted">{sub}</p>}</div>;
}

function ClassTable({ title, rows }: { title: string; rows: ClassMetric[] }) {
  return (
    <section className="card overflow-x-auto p-5">
      <h2 className="section-title mb-3">{title}: precision, recall, F1</h2>
      <table className="w-full">
        <thead><tr><th className="th">Class</th><th className="th text-right">Precision</th><th className="th text-right">Recall</th><th className="th text-right">F1</th><th className="th text-right">Examples</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.label}>
            <td className="td">{r.label}</td>
            <td className="td whitespace-nowrap text-right num">{r.predicted ? pctCount(r.correct, r.predicted) : "n/a"}</td>
            <td className="td whitespace-nowrap text-right num">{r.support ? pctCount(r.correct, r.support) : "n/a"}</td>
            <td className="td text-right num">{pct(r.f1)}</td>
            <td className="td text-right num">{r.support}{r.small && r.support ? <span className="text-status-risk"> ⚠ fewer than 5</span> : ""}</td>
          </tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function Confusion({ title, data }: { title: string; data: { labels: string[]; matrix: number[][] } }) {
  return (
    <section className="card overflow-x-auto p-5">
      <h2 className="section-title mb-3">{title}</h2>
      <table className="w-full min-w-[700px]">
        <caption className="mb-2 text-left text-xs text-ink-muted">Rows are the reviewed (true) label; columns are the tagger's label. The diagonal is correct.</caption>
        <thead><tr><th className="th" scope="col">True \ Tagged</th>{data.labels.map((l) => <th key={l} className="th text-right" scope="col">{l}</th>)}</tr></thead>
        <tbody>{data.labels.map((t, i) => (
          <tr key={t}>
            <th className="td text-left font-semibold" scope="row">{t}</th>
            {data.matrix[i].map((n, j) => (
              <td key={j} className={`td text-right num ${i === j && n ? "bg-status-ok-bg font-semibold text-status-ok" : n ? "bg-status-lost-bg text-status-lost" : "text-ink-muted"}`}>
                {n}{i === j && n ? <span className="sr-only"> correct</span> : ""}
              </td>
            ))}
          </tr>
        ))}</tbody>
      </table>
    </section>
  );
}
