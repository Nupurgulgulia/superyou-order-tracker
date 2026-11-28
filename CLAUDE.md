# SuperYou Order Visibility and Lost-Value Tracker: project context

Read this whole file before writing code. It is the single source of truth for scope, definitions, rules, branding and the current task. If something here conflicts with a guess, this file wins. If something is missing, choose the stated default, record it in `DECISIONS.md`, and continue.

Labels used below: **[BRIEF]** stated in the client problem statement. **[RESEARCH]** found in public sources (often vendor content, treat as direction). **[PROPOSAL]** my suggested design, open to change. **[ASSUMPTION]** must be confirmed with SuperYou. **[CLAIM]** a figure stated by the company, not audited.

---

## 1. Mission and scope

Build an AI-assisted internal tracker that follows every B2B purchase order (PO) from SuperYou's quick-commerce and marketplace buyers, from dispatch to acceptance at the buyer's warehouse, and explains the gap between value ordered and value accepted.

It must answer three questions **[BRIEF]**:
1. **Order level:** where is this PO now, and is it at risk of arriving late or short?
2. **Week level:** how much PO value was raised, accepted, still pending and lost?
3. **Cause level:** which owner and which reason explain each rupee of shortfall? AI reads delivery remarks and notes and tags each loss with an owner and a reason.

Three deliverables, each with a test **[BRIEF]**:
1. **Baseline:** four weeks of POs compared by channel, warehouse and week, with the gap sized in rupees.
2. **Working tracker prototype:** gives the same numbers as the manual baseline and flags at-risk POs before their appointment date.
3. **Root causes of lost value:** each rupee of shortfall tagged with an owner and a reason, with tag accuracy checked against a sample SuperYou reviews.

**In scope:** quick-commerce and marketplace POs. **Out of scope:** consumer (own website) orders, retail-chain trade orders, demand forecasting, stock buffers, SKU planning. Those were researched but are a later phase.

## 2. Business context

- SuperYou is an Indian protein-snacks brand launched in November 2024 **[BRIEF]**. Contract manufacturers make the products, which are stored in 4-5 SuperYou warehouses. SuperYou sells to businesses (quick-commerce apps, online marketplaces, retail chains) that reach consumers **[BRIEF]**.
- A B2B delivery passes through 7-8 parties and handoffs, from the contract manufacturer to the buyer's warehouse (for example Blinkit). Each party runs its own system, so no one can follow a PO end to end **[BRIEF]**.
- SuperYou estimates about 90% of PO value is delivered and accepted, and cannot say where the other ~10% is lost or why **[BRIEF]**. This ~10% is an estimate, not a measurement.
- Data provided: one month of order data in Excel, and read-only access to SuperYou's warehouse system **[BRIEF]**. The Excel file has not been shared yet. Students sign an NDA before the project starts **[BRIEF]**.
- Possible systems, unverified leads **[ASSUMPTION]**: a press headline mentions a SuperYou partnership with Unicommerce for e-commerce and quick-commerce fulfilment; consumer order tracking runs on ClickPost.

## 3. Definitions and rules (authoritative)

- **Purchase order (PO):** an order a buyer sends, listing items, quantities and a requested delivery date **[BRIEF]**.
- **Appointment date:** the delivery slot the buyer's warehouse gives for unloading **[BRIEF]**.
- **GRN (goods received note):** the buyer's record of what it received **and accepted**. Anything ordered but not accepted is lost value **[BRIEF]**.
  - **A GRN covers the accepted part only.** Fully accepted: GRN for the full value. Part rejected: GRN for the accepted part; the refused part is lost value. Fully rejected: no GRN; the whole value is lost. **[PROPOSAL, confirmed as the intended reading]**
  - Some buyers' GRNs also list received and rejected quantities, and refused stock may be returned to SuperYou. Check each buyer's data; record the rejection reason separately.
- **Accepted value** = value on GRNs.
- **Pending** = not yet accepted and still inside its valid window (appointment ahead, or GRN awaited). **[PROPOSAL]**
- **Lost** = ordered minus accepted once the PO is closed (GRN issued, cancelled, or past its validity). **[PROPOSAL]**
- **Bridge identity (must hold exactly, per PO line and per week):** `Raised = Accepted + Pending + Lost`, to the rupee.
- **Week:** Monday to Sunday, IST. Default basis is PO date. Make the basis configurable (PO date, appointment date, GRN date). **[PROPOSAL]**
- Open definitional decisions to settle with SuperYou: partial deliveries, several GRNs for one PO, returns after GRN, PO validity window.

## 4. Order lifecycle and status model

Draft status path **[ASSUMPTION]**; confirm the real stages and the 7-8 parties in the first phase:

```
PO received -> Stock reserved -> Picked and packed -> Dispatched -> In transit
-> Appointment set -> Unloaded -> GRN issued -> Closed
```

Side paths: `PO received -> Cancelled`; `Appointment set -> Rescheduled -> Appointment set`; `Unloaded -> Part rejected -> GRN issued (accepted part only) + Lost value (refused part)`; `Unloaded -> Fully rejected -> Lost value (no GRN)`.

Every transition leaves a dated `status_event`. Reschedules are loops and must be traceable. Never show status by colour alone; always show a text label.

## 5. Data model (canonical)

Field names are guesses until the Excel columns are read. The shape matters: one ledger row per PO line plus an event trail. All source columns map through `mapping.yaml` (source column to canonical field).

| Table | Key fields | Likely source |
|---|---|---|
| `purchase_order` | po_id, buyer, channel, buyer_warehouse, po_date, requested_delivery_date, validity, total_value | Excel |
| `po_line` | po_id, sku, qty_ordered, unit_price, value_ordered | Excel |
| `fulfilment` | po_id, sku, source_warehouse, qty_reserved, qty_packed, batch, expiry, dispatch_date | Warehouse system |
| `shipment` | shipment_id, transporter, dispatch_ts, eta, delivered_ts | Warehouse system or transporter file |
| `appointment` | po_id, appointment_date, slot, reschedule_count | Excel or buyer portal |
| `grn` | grn_no, po_id, grn_date, qty_accepted, value_accepted, qty_rejected, rejection_code | Buyer data in Excel |
| `remark` | po_id, text, source, date | Delivery notes |
| `status_event` | po_line_id, status, timestamp, source_system | Built from the above |
| `loss_tag` | po_line_id, lost_value, owner, reason, confidence, method (AI or human), evidence_text | AI tagger, reviewers (empty until phase 4) |

Rules: every ledger row stores source file, sheet and row number. Every on-screen number traces to ledger rows and then to a source row. The app never writes to any source system.

## 6. Week bridge

Show Raised, Accepted, Pending, Lost by channel, warehouse and week. Display a "Bridge balances: yes/no" check. Every figure opens the list of POs behind it. The tracker must equal the manual baseline for the same period; build the baseline first as the answer key, and treat any difference as a bug to explain.

## 7. Risk rules (later phase) [PROPOSAL]

Plain rules first; thresholds `[__]` are set from the first month of data and live in `rules.yaml`.

| Check | Flag |
|---|---|
| Not dispatched [__] days before appointment | At risk: late |
| Reserved or packed quantity below PO quantity | At risk: short |
| Transit time above the usual for the route | At risk: late |
| Appointment moved or missed | At risk: late |
| Remaining shelf life below the buyer's minimum | At risk: short |
| PO validity ending soon with no GRN | At risk: late |

Order status labels: on track, at risk (late), at risk (short), accepted, partly accepted, lost. Validate flags by replaying past orders and checking they fired before the appointment date.

## 8. AI tagging design (later phase) [PROPOSAL]

- Only remark text and light context (PO, item, quantity gap, dates) go to the model. **Values and totals stay in rules; the model never edits them.**
- Output schema per shortfall: `{owner, reason, confidence, evidence, needs_review}`. A tag with no quoted evidence goes to review. "Unknown" is allowed. Allow more than one tag per line when several causes split the value.
- Low confidence goes to a review queue; humans tag; SuperYou reviews a sample; report accuracy per owner and reason, including a confusion view; tune the taxonomy and prompt.
- Draft owners: contract manufacturer, SuperYou warehouse, transporter, buyer warehouse, buyer or platform team, PO or data error, unknown.
- Draft reasons: short stock or under-supply, expiry or shelf life, damage, missed or changed appointment, quantity mismatch, label barcode or document error, PO cancelled or expired, unknown.
- Remarks may mix English, Hindi and shorthand; test on real examples early.
- The tagger must be provider-agnostic and **off by default** (data is under NDA).

## 9. Screens

- **Order:** PO search; header (buyer, channel, warehouse, PO date, appointment date); status path with date, quantity and rupee value at each stage; line table (ordered, reserved, dispatched, accepted, lost); remarks panel; risk flag (later).
- **Week:** the four headline figures and bridge check; weekly trend; filters (channel, warehouse, week); click-through to POs; Data Quality tab.
- **Cause (later):** lost value by owner and reason with the evidence line, review queue, tag-accuracy panel.
- Extra metrics once the basics balance: fill rate by value, appointment adherence, GRN acceptance %, PO ageing, value at risk today.

## 10. Branding (SuperYou)

Personality: bold, confident, performance-led, premium but accessible. The wordmark is uppercase and bold; typography is structured and modern; benefits and key numbers are shown clearly without clutter; consistency across screens. **[RESEARCH]** based on a third-party design studio's brand analysis, not an official guide.

This is an internal operations tool: express the brand through colour, type, logo and tone, not decoration.

- **Single source of truth:** `src/styles/brand.css` (CSS variables) and a matching Tailwind theme. No hard-coded colours or fonts elsewhere.
- **Colours:** official palette not retrieved. Order of precedence: (1) a brand kit if provided; (2) otherwise open https://superyou.in and the official logo SVG (https://superyou.in/cdn/shop/files/SVG_Logo.svg) and sample colours from the logo and product packs; (3) record every chosen value and its source in `BRAND.md`. Define `--brand-primary`, `--brand-secondary`, `--brand-accent`, `--ink`, `--surface`, `--surface-alt`, `--line`, plus separate semantic status colours (on track, at risk, lost, pending) that stay distinguishable from the brand colours and pass WCAG AA.
  - Fill from the official kit when available: primary `[HEX]`, secondary `[HEX]`, accent `[HEX]`.
- **Typography:** identify the families used on superyou.in (inspect its stylesheet). Use the same families if web-licensed; otherwise the closest Google Fonts pair (heavy structured sans for headings, highly readable sans for body) and note the substitution in `BRAND.md`. Uppercase bold headings sparingly for section titles and key labels; body in sentence case.
- **Logo:** use the official file if supplied; otherwise a plain uppercase "SUPERYOU" text wordmark in the heading font, marked TODO. Never redraw or approximate the logo.
- **Images:** no celebrity or personal photos, no product photography unless supplied.
- **Voice:** short, direct, benefit-first labels (for example "Lost value this week", "Needs action today"). No jokes or slang in data labels.
- **Layout:** clean light theme by default, generous spacing, rounded corners, top bar with logo, footer "Confidential: SuperYou data".
- **Accessibility:** AA contrast, visible focus states, keyboard navigation, responsive down to tablet width.

## 11. Tech stack and conventions

- Backend: Python 3.11, FastAPI, pandas, openpyxl, SQLite (or DuckDB), pytest. Frontend: React, TypeScript, Vite, Tailwind, a charting library.
- Runs locally with one command. README covers setup and a one-line command to load the synthetic dataset.
- Config files: `mapping.yaml`, `rules.yaml`, `brand.css`. Docs: `README.md`, `BRAND.md`, `DECISIONS.md`.
- Work in small tested steps. Do not add features outside the current task.

## 12. Testing and quality bar

- Unit tests: status engine; the GRN rule (full, part, none); bridge identity for every PO line and week; IST week bucketing; ingestion validator.
- A reconciliation script recomputes the weekly bridge independently from raw rows with plain pandas and fails on a one-rupee difference.
- Ingestion validation reports (never silently drops): duplicate PO lines, missing dates, negative or non-numeric quantities, value totals not matching line sums, GRN value above ordered value, unmapped columns. Show them in a Data Quality view.
- No number on screen without a source trail.

## 13. Data handling and NDA

- Order data is confidential. Do not commit real data to git; add data folders to `.gitignore`.
- Do not send order data to external services. Before any remark text goes to an external AI service, confirm what the NDA allows. Support redaction of buyer names and personal data.
- Never mix synthetic and real data. Show a visible "Synthetic demo data" badge when synthetic data is loaded.
- Do not invent real SuperYou data, buyer names, rupee figures or logos.

## 14. Roadmap (prompt sequence)

1. **Task 1 (done):** foundation, brand system, ingestion, PO ledger, status engine, weekly bridge, Order and Week screens, on synthetic data.
2. Risk rules and Order-screen alerts (done, Task 2).
3. AI tagger for owner and reason, with review queue (done, Task 2; LLM off by default).
4. Cause screen and the accuracy test against SuperYou's reviewed sample (done on synthetic data; real sample pending).
5. Hardening: real Excel mapping, baseline reconciliation, handover notes.

Phase order for the project: Map (statuses, parties, fields, definitions) -> Baseline (by hand) -> Track (ledger, rules, bridge, flags) -> Explain (AI tags, review, accuracy). The brief gives no calendar.

## 15. Open questions for SuperYou

1. A guide to every Excel column, and what the warehouse system adds.
2. Definition of lost value, including partial deliveries and several GRNs per PO.
3. Where appointment dates and delivery remarks come from for each buyer.
4. A sample of already-reviewed losses, for the tag-accuracy test.
5. Who owns each handoff, so each owner tag maps to a real team.
6. What the NDA allows regarding sending data to an AI service.
7. Official brand kit: hex codes, fonts, logo file.
8. Which system(s) hold stock and shipments (Unicommerce? ClickPost? other).

## 16. Background research (condensed)

Use this to inform design and reason codes, not as ground truth. Much of it is vendor content.

**Company [RESEARCH / CLAIM]:** launched Nov 2024, Mumbai, built under Think9 Consumer; co-founders Ranveer Singh and Nikunj Biyani. Company-stated figures: about 100 Cr run-rate in ~6 months on 4 SKUs, 150 Cr ARR and 15 million+ units at year one, about 200 Cr stated at the Dec 2025 round. Series B of 63 Cr (Dec 2025) led by V3 Ventures with Rainmatter and others. Products: protein wafers (10g, 20g, minis), multigrain chips, yeast protein powder, creatine, Power Puffs, a Starbucks protein-coffee tie-up. Channels: quick commerce (reported around half of sales mid-2025), marketplaces, own site, 4,500+ stores. Contract manufacturing; co-founder named inventory planning and agility as the main internal challenge.

**Industry [RESEARCH]:** protein snacking is growing and consolidating (ITC bought Yoga Bar; Zydus bought RiteBite Max Protein for 390 Cr in Oct 2024). Market-size estimates vary widely by definition.

**Competitors [RESEARCH]:** RiteBite Max Protein (Zydus), Yoga Bar (ITC; a public Unicommerce case study claims 99.9% order fulfilment), The Whole Truth, Phab, MuscleBlaze and others. Little public detail on their inventory systems.

**Quick-commerce operations in India [RESEARCH, vendor sources]:** platforms penalise short supply against a PO (fill-rate working benchmark roughly 95-98%); expiry rejections against shelf-life norms (guides cite 60-120 days, one cites 90+ for Blinkit); pre-booked unloading appointment windows, with missed slots causing bounced trucks; return-to-vendor charges for near-expiry, damaged or failed stock; quick-commerce return rates quoted at 6-12%; restock cadence of 24-48 hours; long platform payment cycles. These suggest likely reason codes but are not SuperYou's data.

**Common inventory-system bottlenecks (grouped):** data silos and stale data; inaccurate counts and phantom stock; forecast error and bullwhip; long or erratic lead times and single-source supply; expiry and weak first-expiry-first-out discipline; channel allocation conflicts and SKU sprawl; missed appointments, GRN errors, returns; cash tied in stock and platform penalties; manual processes and local optimisation.

**Goldratt / Theory of Constraints (from secondary summaries, not the books):** only the constraint limits output; five focusing steps (identify, exploit, subordinate, elevate, repeat); judge decisions by throughput, inventory and operating expense; drum-buffer-rope; in distribution the constraint is usually the market. Use in this project as a lens: the Cause view should reveal which owner and reason hold the largest share of lost value, and fix that first. Buffers, forecasting and allocation are a later phase.

## 17. Current task: Task 1 (first build)

You are a senior full-stack engineer and product designer. Build the first vertical slice described in sections 3 to 6, 9 and 10, in SuperYou branding.

**Build:**
1. Project foundation and the SuperYou brand system (`brand.css`, Tailwind theme, `BRAND.md`).
2. Excel ingestion driven by `mapping.yaml`, with validation and a Data Quality report.
3. The PO ledger (one row per PO line) and the `status_event` trail.
4. The status engine with the statuses in section 4, applying the GRN rule in section 3.
5. The weekly bridge (Raised, Accepted, Pending, Lost) by channel, warehouse and week, with click-through.
6. The Order screen and the Week screen.

**Data:** the real Excel file is not available yet. Generate a clearly labelled SYNTHETIC dataset (about 4 weeks, 3 channels, 4 warehouses, 15 SKUs, a realistic mix of full, part and failed deliveries), with a visible "Synthetic demo data" badge. Make real columns pluggable through `mapping.yaml`.

**Do not build yet:** AI tagging, the Cause screen, risk flags. Leave clean extension points (`loss_tag` table, a `risk_rule` module, a tagger interface).

**Done when:** the app runs locally with the synthetic dataset; Order and Week screens are in SuperYou branding; all tests in section 12 pass including the independent reconciliation script; `README.md`, `BRAND.md` and `DECISIONS.md` exist; and you list what you still need from me (Excel file, brand kit, logo, warehouse system fields).

**Do not:** guess Excel columns, invent real data, merge "pending" and "lost", change definitions without logging them in `DECISIONS.md`, or add features outside this scope.

## 18. Source artifacts from the planning session

- Solution deck: https://claude.ai/artifact/7SgBReZfhnSC3a2vpSjhT8
- Build blueprint and workflow: https://claude.ai/artifact/F7XEVmifySvwuNwyU134Qb
- Research part 1 (company, industry, competitors, Goldratt): https://claude.ai/artifact/SiCzL4zoEdBSVCd2AVBM7H
- Research part 2 (bottlenecks, D2C practice, adoption plan): https://claude.ai/artifact/Ewnjk9WJrZF3V6fFaRn17T
- Client problem statement: Mesa AI Lab, "SuperYou: Order Visibility and Lost-Value Dashboard" (PDF).

## 19. Build snapshot (28 November 2026)

Read this to know what exists before changing anything. Details and every default chosen are in `DECISIONS.md` (ids D, W, S, M, I, T for Task 1; R, G, V for Task 2).

**Built and tested (all on synthetic data):**
- Task 1: ingestion via `mapping.yaml` with validation; PO ledger and `status_event` trail; status engine; weekly bridge; Week, Order and Data Quality screens; zero-paise `reconcile.py`.
- Task 2 (roadmap items 2 to 4 in section 14):
  - Six risk rules (`config/rules.yaml`, thresholds default, not calibrated), stored in `risk_flag` with skips in `risk_log`. Order-screen risk panel, "Value at risk today" on the Week screen, and the At risk worklist. `scripts/replay_risk.py` scores flags against what happened later.
  - Loss components (`loss_component`, rule-based rupees that sum to lost value). Taxonomy in `config/taxonomy.yaml` (PROPOSAL). Structured and Keyword taggers (offline); LLM tagger (provider-agnostic, OFF behind three gates, `--dry-run` payload); redaction (`app/redact.py`); `scripts/tag.py`.
  - Review queue (Cause → Review). Human tags are never overwritten; every change goes to `tag_audit`. The hosted demo is read-only.
  - Cause screen (Pareto by owner and by reason, owner-by-reason matrix, "Cause totals balance", coverage, awaiting review). Accuracy report (`scripts/accuracy.py`, Cause → Accuracy) against a reviewed sample; synthetic gold labels come from `generate_synthetic.py` (`--hard-remarks`).
- Tests: 103 backend (pytest), 9 frontend (Vitest), reconcile, replay and accuracy in `run.ps1 -Test` and `.github/workflows/ci.yml`. Migration 002 adds the Task 2 tables (001 unchanged).
- Hosted demo: synthetic, hard remarks, read-only (`deploy/`, `api/index.py`, `vercel.json`).

**Measured on synthetic data (seed 7). NOT evidence of real performance:** risk replay recall 61%, precision 49% (hard-remark build); tag accuracy 96.2% (75 of 78) with templated remarks and 62.8% (49 of 78) with hard remarks. No tagger was tuned to these numbers.

**What changes when real data arrives (checklist):**
1. Sign-off: confirm the NDA scope, store real files only under `data/real/` (git-ignored), and never run `build_demo_db.py` or deploy with real data.
2. Map columns: edit `backend/config/mapping.yaml` sheet and column names; load with `python scripts/load.py ../data/real/<file>.xlsx`; clear the Data Quality report (unmapped columns, missing sheets, bad quantities). Confirm where full rejections come from (DECISIONS D7) and whether a GRN lists rejected quantities and codes.
3. Settle definitions with SuperYou and log them: validity window (D5), several GRNs per line (D4), returns after GRN, partial deliveries; set `as_of`.
4. Baseline: build the four-week manual baseline and run `scripts/reconcile.py`; treat any difference as a bug to explain.
5. Calibrate risk: set each threshold in `rules.yaml` from the real distribution (lane transit times, buyer shelf-life norms in `min_days_by_buyer`, dispatch lead times); run `scripts/replay_risk.py`; review recall and precision with SuperYou; then set `calibrated: true`.
6. Confirm the taxonomy: owners mapped to real teams, reasons, buyer rejection codes (the real code list will differ), keyword rules tested on real English, Hindi and shorthand remarks. Remove the synthetic per-buyer override in `rules.yaml`.
7. Redaction: add real buyer, transporter and warehouse names (taken from the data automatically) and check a sample of redacted remarks by eye.
8. Accuracy: get SuperYou's reviewed sample in `docs/reviewed_sample_template.csv` format; run `python scripts/accuracy.py --sample <file>`; report per owner and reason with counts; agree any target with SuperYou only after seeing it.
9. LLM tagger (optional): only after NDA clearance, `pip install anthropic`, run `--dry-run` and have SuperYou inspect the payload; then set `tagging.llm_enabled: true`, set the key variable and run with `--allow-external`.
10. Reviews survive only until the next reload (G11): export or re-apply reviews before reloading a new month.

**Unfinished or deliberately not built:** no export or import of human reviews across reloads; no per-buyer appointment or remark sources (unknown until the data arrives); no warehouse-system integration (read-only access not yet given); thresholds, taxonomy and code map are placeholders; extra metrics from section 9 (fill rate by value, appointment adherence, PO ageing) not built.

Last updated: 28 November 2026.
