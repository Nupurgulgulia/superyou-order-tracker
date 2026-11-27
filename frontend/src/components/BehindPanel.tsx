import { useEffect, useState } from "react";
import { api, BehindPo, Filters, Measure } from "../api";
import { BASIS_LABEL, MEASURE_LABEL, rupees, weekLabel } from "../format";
import { Empty, MeasureDot, OutcomeLabel, Panel, SourceTrail } from "./ui";

/** Click-through: the POs and lines behind one bridge figure, with source rows. */
export function BehindPanel({ measure, filters, onClose }: { measure: Measure; filters: Filters; onClose: () => void }) {
  const [data, setData] = useState<{ total: number; pos: BehindPo[] } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { api.behind(measure, filters).then(setData); }, [measure, filters]);

  const scope = [filters.week && weekLabel(filters.week), filters.channel, filters.warehouse].filter(Boolean).join(" · ") || "All weeks, channels and warehouses";
  return (
    <Panel onClose={onClose} title={
      <div>
        <h2 className="flex items-center gap-2 font-heading text-xl font-extrabold"><MeasureDot measure={measure} />{MEASURE_LABEL[measure]} value: POs behind the figure</h2>
        <p className="mt-1 text-sm text-ink-muted">{scope} · week by {BASIS_LABEL[filters.basis]}</p>
      </div>
    }>
      {!data ? <p className="text-sm text-ink-muted">Loading…</p> : data.pos.length === 0 ? <Empty>No POs carry this value.</Empty> : (
        <>
          <p className="mb-3 text-sm"><span className="font-semibold num">{rupees(data.total)}</span> across {data.pos.length} POs. Totals equal the figure on the Week screen.</p>
          <table className="w-full">
            <thead><tr><th className="th">PO</th><th className="th">Buyer</th><th className="th">Channel</th><th className="th text-right">{MEASURE_LABEL[measure]}</th><th className="th"><span className="sr-only">Lines</span></th></tr></thead>
            <tbody>
              {data.pos.map((p) => (
                <FragmentRow key={p.po_id} p={p} open={open === p.po_id} toggle={() => setOpen(open === p.po_id ? null : p.po_id)} />
              ))}
            </tbody>
          </table>
        </>
      )}
    </Panel>
  );
}

function FragmentRow({ p, open, toggle }: { p: BehindPo; open: boolean; toggle: () => void }) {
  return (
    <>
      <tr>
        <td className="td whitespace-nowrap"><a className="linkish font-semibold" href={`#/order/${encodeURIComponent(p.po_id)}`}>{p.po_id}</a></td>
        <td className="td">{p.buyer}</td>
        <td className="td">{p.channel}</td>
        <td className="td text-right font-semibold num">{rupees(p.value)}</td>
        <td className="td text-right">
          <button className="text-xs font-semibold linkish" aria-expanded={open} onClick={toggle}>{open ? "Hide" : "Show"} {p.lines.length} line{p.lines.length > 1 ? "s" : ""}</button>
        </td>
      </tr>
      {open && (
        <tr><td colSpan={5} className="border-b border-line bg-surface-alt px-3 py-2">
          <table className="w-full">
            <thead><tr><th className="th">SKU</th><th className="th">Status</th><th className="th">Outcome</th><th className="th text-right">Value</th><th className="th">Source</th></tr></thead>
            <tbody>{p.lines.map((l) => (
              <tr key={l.po_line_id}>
                <td className="td"><span className="font-medium">{l.sku}</span> <span className="text-ink-muted">{l.sku_name}</span></td>
                <td className="td">{l.current_status}</td>
                <td className="td"><OutcomeLabel outcome={l.outcome} /></td>
                <td className="td text-right num">{rupees(l.value)}</td>
                <td className="td"><SourceTrail t={l} /></td>
              </tr>
            ))}</tbody>
          </table>
        </td></tr>
      )}
    </>
  );
}
