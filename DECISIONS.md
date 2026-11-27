# DECISIONS.md

Defaults chosen where the brief left something open. Each is a **[PROPOSAL]** to confirm with SuperYou unless marked otherwise. Definitions in CLAUDE.md section 3 are applied unchanged; nothing here redefines them.

## Definitions and rules

| # | Decision | Why | Where |
|---|---|---|---|
| D1 | Money is stored and compared as **integer paise**. Values are qty × unit price, rounded to the paisa. | The bridge identity must hold exactly; floats cannot guarantee that. | `ledger`, `status_engine.py` |
| D2 | **Line value = ordered qty × unit price.** A different "Line Value" in the source is kept out and flagged (`line_value_mismatch`). The PO header total is never used for figures; a mismatch is flagged (`total_mismatch`). | One rule for every buyer; header totals often include tax or rounding. | `ingest.py` |
| D3 | **Closure precedence:** GRN issued → closed; else PO cancelled → closed; else full rejection at unloading → closed; else past validity date → closed (expired). Otherwise open. | Mirrors CLAUDE.md "closed = GRN issued, cancelled, or past validity", plus the brief's "fully rejected: no GRN, whole value lost". | `status_engine.evaluate` |
| D4 | **A line is closed at its first GRN.** If several GRNs exist for one line, all GRNs dated on or before the as-of date are summed as accepted value. A GRN arriving after closure still counts (the line's figures move). | Open question "several GRNs for one PO"; summing is the simplest reading consistent with "accepted = value on GRNs". | `status_engine.evaluate` |
| D5 | **Validity date** = the source's PO expiry date. If missing, PO date + `default_validity_days` (10) from `settings.yaml`. A line is past validity when as-of date > validity date (the last valid day is still open). | Open question "PO validity window". 10 days is a placeholder. | `settings.yaml` |
| D6 | **As-of date** ("today", IST): `settings.yaml` `as_of`. `today` = current IST date, except synthetic data uses the date stored in its `_SYNTHETIC` sheet (27 Nov 2026) so results are reproducible. Facts dated after the as-of date are ignored. | Pending vs lost depends on "today"; replaying the past needs a fixed date. | `ledger.resolve_as_of` |
| D7 | **Full rejection needs its own source.** A fully rejected delivery has no GRN, so it is read from a separate `rejection` table (an unloading or refusal note). This table is an addition to the canonical model. | Without it, a refused delivery is indistinguishable from "GRN awaited". Real source to be confirmed (question 3). | `mapping.yaml`, migration 001 |
| D8 | **Pending and lost are never merged.** A line is either open (pending = gap) or closed (lost = gap); never both. Tests enforce this on every line. | Brief rule. | tests |
| D9 | GRN value above ordered value is **kept as reported and flagged** as an error; that line's lost value becomes negative so the identity still holds and the problem is visible. | Never silently change source values. | `ingest.py` |

## Weeks

| # | Decision | Why |
|---|---|---|
| W1 | Week = Monday to Sunday in IST. Week key is the ISO date of the Monday. | Brief. |
| W2 | Naive dates and datetimes in Excel are taken as IST. Timezone-aware values are converted to IST before bucketing. | Excel exports carry no zone; Indian operations run in IST. |
| W3 | Default basis = PO date (`settings.yaml week_basis`). The Week screen can switch to appointment date or GRN date. Lines with no date for the chosen basis go to an **"Unassigned" / "No date"** bucket, so every line is in exactly one week and the identity holds per week. | Brief asks for a switchable basis; an unassigned bucket avoids dropping lines. |
| W4 | Appointment-date basis uses the **latest** booking (after reschedules). | The latest slot is the operative one. |

## Status engine

| # | Decision |
|---|---|
| S1 | Events are dated to the day (IST). Events on the same day are ordered by stage rank (PO received → … → Closed). |
| S2 | The first appointment booking emits "Appointment set"; each later booking emits "Rescheduled" then "Appointment set", so the loop is traceable. Bookings are one row per booking in the source. |
| S3 | "In transit" is dated by the shipment's dispatch timestamp (falls back to fulfilment dispatch date). "Unloaded" is the shipment's delivered timestamp. |
| S4 | Quantities from several fulfilment rows for one line are summed; the earliest date is used for the stage. |
| S5 | "Part rejected" is emitted when a GRN carries a rejected quantity; "Fully rejected" when a rejection record exists and no GRN does. |
| S6 | Outcome labels: pending (open), accepted (closed, nothing lost), partly accepted (closed, some accepted, some lost), lost (closed, nothing accepted). Risk labels (on track / at risk) come in Task 2. |

## Dimensions

| # | Decision | Why |
|---|---|---|
| M1 | **"Warehouse" in the bridge = SuperYou's dispatching warehouse**: the fulfilment row's source warehouse, else the PO header's source warehouse, else "Unknown". The buyer's warehouse is stored and shown on the Order screen. | The brief's 4-5 warehouses are SuperYou's. Confirm whether a buyer-DC view is also wanted. |
| M2 | "Channel" is taken from the PO header. Synthetic channels are two quick-commerce platforms and one marketplace, labelled "(synthetic)". | Brief asks for 3 channels; real channel list to be confirmed. |

## Ingestion

| # | Decision |
|---|---|
| I1 | All source column names live in `mapping.yaml`. Unmapped columns and sheets are reported (info). A sheet missing a required canonical column is skipped and reported (error). Missing PO header or PO line sheets are errors; other missing sheets are warnings. |
| I2 | Rows that cannot be used (bad key, non-numeric/negative/fractional quantity, bad price, duplicate PO line, line without a header, GRN for an unknown line, GRN without a date) are **excluded from the ledger and listed** in the Data Quality report with the action taken. Duplicates keep the first row. |
| I3 | Missing PO date: line kept, week "Unassigned", reported as error. Missing requested delivery date: kept, warning. |
| I4 | One dataset at a time. Every load clears the previous one, so synthetic and real data are never mixed. The `dataset_kind` (synthetic/real) comes from the presence of the `_SYNTHETIC` marker sheet. |
| I5 | Every source-derived row stores source file, sheet and Excel row number (header = row 1). |

## Technical

| # | Decision | Why |
|---|---|---|
| T1 | SQLite with a minimal forward-only migration runner (`app/migrations/*.sql`). | Brief; no extra dependency. |
| T2 | The ledger has a CHECK constraint `raised = accepted + pending + lost`, so a broken row cannot be stored. | Defence in depth. |
| T3 | Reconciliation tolerance is **zero paise** (stricter than the one-rupee bar). It recomputes from raw Excel with plain pandas and does not import the status engine, ingest or ledger code. | Independence of the answer key. |
| T4 | The Python virtualenv defaults to `%USERPROFILE%\.venvs\superyou-tracker` (override `SUPERYOU_VENV`). | Deep project paths exceeded Windows' 260-character limit when installing pandas. |
| T5 | Python 3.11 was installed per-user with winget for this build (approved by the user). | Machine had no Python. |
| T6 | Tailwind 3 (JS config) rather than 4, so the theme can map one-to-one onto `brand.css` variables. Recharts for charts. Hash routing, no router library. | Fewer moving parts. |

| T7 | **Vercel deployment = synthetic demo only.** Static React build plus a Python function (`api/index.py`) that reads a prebuilt, committed `deploy/synthetic_demo.db`, copied to `/tmp` on cold start. Only the function's runtime dependencies go in the root `requirements.txt` (FastAPI, PyYAML). The repo and the site are public, at the user's choice (28 Nov 2026). | Keeps the NDA line clear: real data stays local. A read-only database avoids needing persistent storage. |

## Synthetic data

- Generated by `backend/scripts/generate_synthetic.py` (seed 7): 4 IST weeks (26 Oct to 22 Nov 2026), 3 channels, 5 synthetic buyers, 4 warehouses, 8 buyer DCs, 15 SKUs, about 100 POs and 420 lines. Outcome mix gives about 13% of closed value lost.
- All names carry "Synthetic" / "SYN-". Prices, SKUs and remarks are invented placeholders, not SuperYou data.
- Three harmless data-quality issues are planted so the Data Quality view has content (a header total mismatch, a missing requested delivery date, an unmapped column). `--clean` omits them.
