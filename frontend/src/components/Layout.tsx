import { ReactNode } from "react";
import type { Meta } from "../api";
import { date } from "../format";

const NAV = [
  { href: "#/week", label: "Week", match: "week" },
  { href: "#/order", label: "Order", match: "order" },
  { href: "#/risk", label: "At risk", match: "risk" },
  { href: "#/cause", label: "Cause", match: "cause" },
  { href: "#/quality", label: "Data quality", match: "quality" },
];

export function Layout({ route, meta, children }: { route: string; meta: Meta | null; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 btn">Skip to content</a>
      <header className="border-b-4 border-brand-primary bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-6 py-3">
          {/* TODO(brand): replace this text wordmark with the official logo file once SuperYou supplies it. */}
          <a href="#/week" className="font-heading text-2xl font-black uppercase tracking-tight text-ink" aria-label="SuperYou order tracker home">
            SUPERYOU
          </a>
          <span className="hidden text-xs font-semibold uppercase tracking-widest text-ink-muted sm:inline">Order visibility and lost value</span>
          <nav aria-label="Main" className="flex gap-1">
            {NAV.map((n) => {
              const active = route.startsWith(n.match);
              return (
                <a key={n.href} href={n.href} aria-current={active ? "page" : undefined}
                  className={`rounded-pill px-4 py-1.5 text-sm font-semibold ${active ? "bg-brand-strong text-ink-inverse" : "text-ink hover:bg-surface-alt"}`}>
                  {n.label}
                </a>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-xs text-ink-muted">
            {meta?.synthetic && (
              <span className="rounded-pill border-2 border-status-risk bg-status-risk-bg px-3 py-1 font-bold uppercase tracking-wide text-status-risk" role="note">
                ⚠ Synthetic demo data
              </span>
            )}
            {meta?.loaded && <span>As of {date(meta.dataset.as_of)} IST · {meta.dataset.source_file}</span>}
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-6 py-6">{children}</main>
      <footer className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-2 px-6 py-3 text-xs text-ink-muted">
          <span className="font-semibold">Confidential: SuperYou data</span>
          <span>Read-only. Never writes to any source system.</span>
        </div>
      </footer>
    </div>
  );
}
