import { Fragment, useEffect, useState } from "react";
import { api, LedgerLine, PoDetail, PoSummary, Stage } from "../api";
import { BalanceCheck, CalibrationNote, Empty, MeasureDot, OutcomeLabel, SourceTrail } from "../components/ui";
import { date, MEASURE_LABEL, qty, rupees } from "../format";

export function OrderScreen({ poId }: { poId?: string }) {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-heading text-3xl font-black uppercase tracking-tight">Order view</h1>
        <p className="text-sm text-ink-muted">Where a PO is now, and what happened to its value at each stage.</p>
      </div>
      <PoSearch current={poId} />
      {poId ? <PoView poId={poId} /> : <Empty>Search for a PO number, buyer or SKU to open an order.</Empty>}
    </div>
  );
}

function PoSearch({ current }: { current?: string }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<PoSummary[]>([]);
  const [show, setShow] = useState(!current);
  useEffect(() => {
    const h = setTimeout(() => api.search(q).then(setResults), 150);
    return () => clearTimeout(h);
  }, [q]);
  return (
    <section className="card p-4">
      <label htmlFor="po-search" className="section-title">Find a PO</label>
      <div className="mt-2 flex flex-wrap gap-2">
        <input id="po-search" className="field flex-1 min-w-[16rem]" placeholder="PO number, buyer or SKU" value={q}
          onChange={(e) => { setQ(e.target.value); setShow(true); }} onFocus={() => setShow(true)} />
        {current && <button className="btn" onClick={() => setShow(!show)} aria-expanded={show}>{show ? "Hide results" : "Show results"}</button>}
      </div>
      {show && (
        <div className="mt-3 max-h-72 overflow-y-auto">
          <table className="w-full">
            <thead><tr><th className="th">PO</th><th className="th">Buyer</th><th className="th">Channel</th><th className="th">PO date</th><th className="th text-right">Raised</th><th className="th text-right">Lost</th><th className="th">Outcome</th></tr></thead>
            <tbody>{results.map((r) => (
              <tr key={r.po_id} className={r.po_id === current ? "bg-brand-tint" : "hover:bg-surface-alt"}>
                <td className="td"><a className="linkish font-semibold" href={`#/order/${encodeURIComponent(r.po_id)}`} onClick={() => setShow(false)}>{r.po_id}</a></td>
                <td className="td">{r.buyer}</td><td className="td">{r.channel}</td><td className="td">{date(r.po_date)}</td>
                <td className="td text-right num">{rupees(r.raised)}</td><td className="td text-right num">{rupees(r.lost)}</td>
                <td className="td"><OutcomeLabel outcome={r.outcome} /></td>
              </tr>
            ))}</tbody>
          </table>
          {results.length === 0 && <Empty>No PO matches “{q}”.</Empty>}
        </div>
      )}
    </section>
  );
}

function PoView({ poId }: { poId: string }) {
  const [po, setPo] = useState<PoDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setPo(null); setErr(null); api.po(poId).then(setPo).catch((e) => setErr(String(e))); }, [poId]);
  if (err) return <Empty>Could not open {poId}. {err}</Empty>;
  if (!po) return <p className="text-sm text-ink-muted">Loading {poId}…</p>;
  const h = po.header;
  const lastAppt = po.appointments[po.appointments.length - 1];
  const reschedules = Math.max(0, po.appointments.length - 1);

  return (
    <>
      <section className="card p-5" aria-label="PO header">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-ink-muted">Purchase order</p>
            <h2 className="font-heading text-2xl font-extrabold">{String(h.po_id)}</h2>
          </div>
          <div className="flex items-center gap-2"><span className="text-sm text-ink-muted">Outcome</span><OutcomeLabel outcome={po.outcome} /></div>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-4">
          <Field k="Buyer" v={h.buyer} /><Field k="Channel" v={h.channel} />
          <Field k="SuperYou warehouse" v={h.source_warehouse} /><Field k="Buyer warehouse" v={h.buyer_warehouse} />
          <Field k="PO date" v={date(h.po_date as string)} /><Field k="Requested delivery" v={date(h.requested_delivery_date as string)} />
          <Field k="Appointment date" v={lastAppt ? `${date(lastAppt.appointment_date)}${lastAppt.slot ? `, ${lastAppt.slot}` : ""}${reschedules ? ` (rescheduled ${reschedules}×)` : ""}` : "Not set"} />
          <Field k="PO valid until" v={date(h.validity_date as string)} />
        </dl>
        <p className="mt-3"><SourceTrail t={h} /></p>
      </section>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="PO value">
        {(["raised", "accepted", "pending", "lost"] as const).map((m) => (
          <div key={m} className="card p-4">
            <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-ink-muted"><MeasureDot measure={m} />{MEASURE_LABEL[m]}</span>
            <span className="mt-1 block font-heading text-xl font-extrabold num">{rupees(po.totals[m])}</span>
          </div>
        ))}
      </section>
      <BalanceCheck ok={po.balances} detail="for this PO" />

      {po.risk.flags.length > 0 && (
        <section className="card border-l-4 border-l-status-risk p-5" aria-label="Risk flags">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="section-title text-status-risk"><span aria-hidden>⚠ </span>Needs action: {po.risk.flags.length} risk flag{po.risk.flags.length > 1 ? "s" : ""}</h2>
            <span className="text-sm">Value at risk <strong className="num">{rupees(po.risk.value_at_risk_paise)}</strong></span>
          </div>
          <ul className="mt-3 space-y-2 text-sm">
            {po.risk.flags.map((f) => {
              const line = po.lines.find((l) => l.po_line_id === f.po_line_id);
              return (
                <li key={f.id} className="flex flex-wrap items-center gap-2">
                  <span className="rounded-pill bg-status-risk-bg px-2.5 py-0.5 text-xs font-semibold text-status-risk">{f.label}</span>
                  <span className="font-medium">{line?.sku}</span>
                  <span>{f.evidence}</span>
                  <span className="whitespace-nowrap text-xs text-ink-muted">rule {f.rule_id}</span>
                </li>
              );
            })}
          </ul>
          <p className="mt-2"><CalibrationNote calibrated={po.risk.calibrated} /></p>
        </section>
      )}

      <section className="card p-5">
        <h2 className="section-title mb-4">Status path</h2>
        <StatusPath stages={po.stages} />
        {po.side_events.length > 0 && (
          <p className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-ink-muted">Also happened:</span>
            {po.side_events.map((s) => <span key={s} className="rounded-pill border border-line bg-surface-alt px-2.5 py-0.5 text-xs font-semibold">{s}</span>)}
          </p>
        )}
      </section>

      <section className="card overflow-x-auto p-5">
        <h2 className="section-title mb-3">Lines</h2>
        <LinesTable lines={po.lines} />
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="card p-5">
          <h2 className="section-title mb-3">Remarks</h2>
          {po.remarks.length === 0 ? <Empty>No remarks for this PO.</Empty> : (
            <ul className="space-y-3">{po.remarks.map((r, i) => (
              <li key={i} className="border-l-4 border-brand-accent pl-3">
                <p className="text-sm">{r.text}</p>
                <p className="text-xs text-ink-muted">{date(r.date)} · {r.source} · <SourceTrail t={r} /></p>
              </li>
            ))}</ul>
          )}
        </section>
        <section className="card p-5">
          <h2 className="section-title mb-3">Inbound, appointments and shipments</h2>
          {po.appointments.length === 0 && po.shipments.length === 0 && po.inbound.length === 0 ? <Empty>No appointment or shipment recorded yet.</Empty> : (
            <ul className="space-y-2 text-sm">
              {po.appointments.map((a, i) => (
                <li key={`a${i}`}>{i === 0 ? "Appointment set" : "Rescheduled to"} <strong>{date(a.appointment_date)}</strong>{a.slot ? `, ${a.slot}` : ""} <span className="text-ink-muted">(booked {date(a.booked_date)})</span> <SourceTrail t={a} /></li>
              ))}
              {po.inbound.map((r, k) => (
                <li key={`i${k}`}>From manufacturer {r.manufacturer ?? "unknown"} ({r.sku}): dispatched {date(r.cm_dispatch_date)}, expected {date(r.expected_receipt_date)}, {r.received_date ? `received ${date(r.received_date)}` : "not yet received"} <SourceTrail t={r} /></li>
              ))}
              {po.shipments.map((s) => (
                <li key={s.shipment_id}>Shipment <strong>{s.shipment_id}</strong> by {s.transporter}: dispatched {date(s.dispatch_ts)}, {s.delivered_ts ? `unloaded ${date(s.delivered_ts)}` : `ETA ${date(s.eta)}`} <SourceTrail t={s} /></li>
              ))}
            </ul>
          )}
          {po.dq_issues.length > 0 && (
            <div className="mt-4 rounded-lg bg-status-risk-bg p-3 text-sm text-status-risk">
              <p className="font-semibold">⚠ Data quality notes for this PO</p>
              <ul className="mt-1 list-disc pl-5">{po.dq_issues.map((d) => <li key={d.id}>{d.message} {d.action}</li>)}</ul>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

function Field({ k, v }: { k: string; v: unknown }) {
  return <div><dt className="text-xs font-semibold uppercase tracking-wide text-ink-muted">{k}</dt><dd className="font-medium">{(v as string) ?? "–"}</dd></div>;
}

function StatusPath({ stages }: { stages: Stage[] }) {
  const legs = Array.from(new Set(stages.map((s) => s.leg)));
  return (
    <div className="space-y-4">
      {legs.map((leg) => (
        <div key={leg}>
          <p className="mb-2 text-xs font-bold uppercase tracking-wider text-ink-muted">
            Leg: {leg}{leg.startsWith("manufacturer") && <span className="ml-2 font-normal normal-case">(assumed stages, to confirm with SuperYou)</span>}
          </p>
          <ol className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-9">
            {stages.filter((s) => s.leg === leg).map((s, i) => <StageCard key={s.status} s={s} i={i} />)}
          </ol>
        </div>
      ))}
    </div>
  );
}

function StageCard({ s, i }: { s: Stage; i: number }) {
  const fromStock = s.applicable_lines === 0;
  const full = !fromStock && s.reached_lines === s.applicable_lines && s.applicable_lines > 0;
  const part = !fromStock && s.reached_lines > 0 && !full;
  const state = fromStock ? "From stock" : full ? "Done" : part ? "Part" : "Not yet";
  return (
    <li className={`relative min-w-0 rounded-xl border p-3 ${full ? "border-ink bg-surface" : part ? "border-status-risk bg-status-risk-bg" : "border-dashed border-line bg-surface-alt"}`}>
      <div className="flex items-start gap-2">
        <span aria-hidden className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${full ? "bg-ink text-ink-inverse" : part ? "bg-status-risk text-ink-inverse" : "border border-line text-ink-muted"}`}>{full ? "✓" : part ? "◐" : fromStock ? "–" : i + 1}</span>
        <span className="text-xs font-bold leading-tight break-words">{s.status}</span>
      </div>
      <p className="mt-2 text-xs font-semibold">{state}{!fromStock && s.applicable_lines > 1 && s.reached_lines > 0 ? ` · ${s.reached_lines}/${s.applicable_lines} lines` : ""}</p>
      <p className="text-xs text-ink-muted">{s.last_date ? (s.first_date !== s.last_date ? `${date(s.first_date)} – ${date(s.last_date)}` : date(s.last_date)) : "–"}</p>
      {s.qty != null && <p className="text-xs num">{s.status === "Closed" ? "Accepted qty" : "Qty"} {qty(s.qty)}</p>}
      {s.value_paise != null && <p className="text-xs font-semibold num">{s.status === "Closed" ? "Accepted " : ""}{rupees(s.value_paise)}</p>}
    </li>
  );
}

function LinesTable({ lines }: { lines: LedgerLine[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <table className="w-full min-w-[980px]">
      <thead>
        <tr>
          <th className="th">SKU</th><th className="th text-right">Ordered</th><th className="th text-right">Reserved</th><th className="th text-right">Dispatched</th>
          <th className="th text-right">Accepted</th><th className="th text-right">Rejected</th>
          <th className="th text-right">Raised</th><th className="th text-right">Accepted ₹</th><th className="th text-right">Pending ₹</th><th className="th text-right">Lost ₹</th>
          <th className="th">Status</th><th className="th">Source</th>
        </tr>
      </thead>
      <tbody>
        {lines.map((l) => (
          <Fragment key={l.po_line_id}>
            <tr className="hover:bg-surface-alt">
              <td className="td">
                <button className="linkish whitespace-nowrap font-semibold" aria-expanded={open === l.po_line_id} onClick={() => setOpen(open === l.po_line_id ? null : l.po_line_id)}>{l.sku}</button>
                <div className="text-xs text-ink-muted">{l.sku_name}</div>
              </td>
              <td className="td text-right num">{qty(l.qty_ordered)}</td>
              <td className="td text-right num">{qty(l.qty_reserved)}</td>
              <td className="td text-right num">{qty(l.qty_dispatched)}</td>
              <td className="td text-right num">{qty(l.qty_accepted)}</td>
              <td className="td text-right num">{l.qty_rejected ? qty(l.qty_rejected) : "–"}</td>
              <td className="td text-right num">{rupees(l.raised_paise)}</td>
              <td className="td text-right num">{rupees(l.accepted_paise)}</td>
              <td className="td text-right num">{rupees(l.pending_paise)}</td>
              <td className="td text-right num font-semibold">{rupees(l.lost_paise)}</td>
              <td className="td"><div className="flex flex-col items-start gap-1"><OutcomeLabel outcome={l.status_label} /><span className="text-xs text-ink-muted">{l.current_status}{l.close_reason ? ` (${l.close_reason})` : ""}</span>
                {l.flags.length > 1 && <span className="text-xs text-status-risk">{l.flags.length} flags</span>}</div></td>
              <td className="td"><SourceTrail t={l} /></td>
            </tr>
            {open === l.po_line_id && (
              <tr><td colSpan={12} className="border-b border-line bg-surface-alt px-4 py-3">
                {l.flags.length > 0 && (
                  <div className="mb-3">
                    <p className="mb-1 text-xs font-bold uppercase tracking-wider text-ink-muted">Risk flags (most severe first)</p>
                    <ul className="space-y-1 text-sm">{l.flags.map((f) => <li key={f.id}><strong>{f.label}</strong>: {f.evidence} <span className="text-xs text-ink-muted">({f.rule_id})</span></li>)}</ul>
                  </div>
                )}
                {l.loss_components.length > 0 && (
                  <div className="mb-3">
                    <p className="mb-1 text-xs font-bold uppercase tracking-wider text-ink-muted">Where the lost value went</p>
                    <ul className="space-y-1 text-sm">{l.loss_components.map((c) => (
                      <li key={c.component_id}>
                        <strong className="num">{rupees(c.value_paise)}</strong> {c.kind_label}{c.source_code ? ` (code ${c.source_code})` : ""}:{" "}
                        owner <strong>{c.owner ?? "untagged"}</strong>, reason <strong>{c.reason ?? "untagged"}</strong>
                        {c.status === "needs_review" && <span className="ml-1 text-xs text-status-risk">⚠ needs review</span>}
                        {c.status === "reviewed" && <span className="ml-1 text-xs text-status-ok">✓ reviewed</span>}
                        {c.evidence_text && <span className="block text-xs text-ink-muted">Evidence: “{c.evidence_text}” · {c.tagger}</span>}
                      </li>
                    ))}</ul>
                  </div>
                )}
                <p className="mb-2 text-xs font-bold uppercase tracking-wider text-ink-muted">Status events for {l.sku}</p>
                <ol className="space-y-1 text-sm">{l.events.map((e) => (
                  <li key={e.id} className="flex flex-wrap gap-x-3">
                    <span className="w-28 text-ink-muted">{date(e.timestamp)}</span>
                    <span className="w-36 font-semibold">{e.status}</span>
                    <span className="w-24 num">{e.qty != null ? `Qty ${qty(e.qty)}` : ""}</span>
                    <span className="w-28 num">{e.value_paise != null ? rupees(e.value_paise) : ""}</span>
                    {e.src_sheet && <span className="text-xs text-ink-muted">{e.src_sheet} · row {e.src_row}</span>}
                  </li>
                ))}</ol>
              </td></tr>
            )}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}
