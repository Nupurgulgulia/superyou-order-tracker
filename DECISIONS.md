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
| S6 | Outcome labels: pending (open), accepted (closed, nothing lost), partly accepted (closed, some accepted, some lost), lost (closed, nothing accepted). Open lines also carry a risk status: on track, at risk (late) or at risk (short). See R1 to R10. |
| S7 | **Fix (Task 2):** a PO header status "Cancelled" now closes a line only from its cancellation date when one is given. Before this, replaying an earlier as-of date would see a cancellation that had not happened yet. Results at the dataset's as-of date are unchanged (reconcile passes). |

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

## Risk rules (Task 2)

| # | Decision | Why |
|---|---|---|
| R1 | Six rules in `config/rules.yaml`. **Every threshold is a placeholder** (`calibrated: false`): not dispatched within 2 days of the appointment; reserved or packed below ordered; transit above the lane's p90 (needs 5 or more past deliveries on that lane); rescheduled once or more, or appointment passed with no unloading; shelf life at delivery below 60 days (per-buyer override); validity ending within 2 days with no GRN. The UI and docs say "default, not calibrated". | Brief; thresholds come from real data. |
| R2 | Only open (pending) lines can be flagged. Closed lines show outcome labels only. | Brief. |
| R3 | Each rule is a pure function over facts known as of a date, reusing the status engine's rule that later-dated facts are ignored. A test re-implements "strip future facts" independently and checks flags are identical. | No hindsight in replay. |
| R4 | Flag value = the line's pending value (never more). "Value at risk today" counts each flagged line once. | Avoids double counting when a line has several flags. |
| R5 | A line with several flags shows the most severe (severity in `rules.yaml`, ties by rule order) and lists all. Severity: not dispatched, short and shelf life = 3; transit and appointment moved = 2; validity = 1. | Short or unshippable stock and missed dispatch are hardest to recover. |
| R6 | Lane = SuperYou warehouse to buyer DC. Transit samples are one per PO (not per line), from deliveries known as of the date. p-th percentile uses nearest rank. | Lines of one PO travel together. |
| R7 | Shelf life is checked only once a batch is known (packed or dispatched). Packed with no expiry, or no appointment and no requested date, is skipped and logged in `risk_log`. Expected delivery = latest appointment date, else requested delivery date. | Logged, never silent. |
| R8 | "Days to appointment" uses the latest known appointment date. | The latest slot is the operative one. |
| R9 | **Replay definition.** A closed line *ended late or short* if it closed with lost value above zero, or was unloaded after its **first** booked appointment date, or its appointment passed and it was never unloaded. It was *warned in time* if flagged on a day at least 1 day before the reference date: the first booked appointment date, or the PO validity date if none was ever booked. Lines still open are not scored. Recall, precision, median lead time (days) and rupees flagged vs later lost are reported, with "synthetic data: not evidence of real performance". | Brief asks for this definition to be logged. |
| R10 | The At risk worklist sorts by value at risk (largest first), then days to appointment (soonest first). | Brief. |
| R11 | **`not_dispatched_late` made stage-aware (Task 3, A1).** Diagnosis on the replay: 64 of 85 flags (75%) fired 2 days before the appointment on lines already reserved or packed that then dispatched normally the day before. That is the synthetic one-day dispatch lead, not a risk. Now: nothing reserved or packed → flag at `days_before_appointment_not_started` (2); reserved or packed → flag at `days_before_appointment_started` (0, the appointment day). Both are in `rules.yaml`; `calibrated` stays false. | See the table below. |

**R11 before and after (synthetic, hard remarks, seed 7; not evidence of real performance)**

| Dataset | Version | Recall | Precision | Median lead | not_dispatched_late flagged / ended late or short |
|---|---|---|---|---|---|
| Task 2 demo data (no coverage set) | Before | 61.0% (64 of 105) | 49.2% (64 of 130) | 2.0 days | 85 / 21 |
| Task 2 demo data (no coverage set) | After | 55.2% (58 of 105) | 96.7% (58 of 60) | 2.0 days | 8 / 8 |
| Current data (with coverage set, A3) | Before | 48.8% (98 of 201) | 57.3% (98 of 171) | 3.0 days | 93 / 29 |
| Current data (with coverage set, A3) | After | 45.8% (92 of 201) | 91.1% (92 of 101) | 3.0 days | 16 / 16 |

**Target not met: recall fell below 61%.** The 6 true positives lost on the Task 2 data were 4 partial refusals at the buyer (DAMAGED, NEAR_EXPIRY, LABEL_ERROR) and 2 lines whose reschedule was booked less than a day before the slot. In the synthetic generator, refusals are drawn at random, with no signal before the appointment. The old rule "caught" them only by flagging almost every line 2 days out, so the old 61% recall was inflated by a near-blanket flag. No change to this rule can recover them legitimately. Setting `days_before_appointment_started: 2` restores the old behaviour. To confirm with SuperYou: on real data, is there a pre-appointment signal for refusals (for example a buyer or DC refusal history)? That would be a new rule, out of this task's scope.

## Loss components and tagging (Task 2)

| # | Decision | Why |
|---|---|---|
| G1 | **Components.** For each closed line with lost value above zero, in order and each capped at what is left: (a) if the line was cancelled or expired with nothing dispatched, the whole lost value is *cancelled or expired before dispatch*; otherwise (b) *not supplied* = (ordered - dispatched) x price, **only when the dispatched quantity is known**; (c) *refused at buyer* = rejected quantity x price with the buyer's code(s); (d) *unexplained residual* = the rest. Unknown dispatch therefore lands in residual, not in "not supplied". Components never go negative and always sum to the line's lost value; tests check per line and against the bridge by week, channel and warehouse for all three week bases. | The brief lists "not supplied" first, which would swallow every cancelled line; making the cancelled/expired case explicit keeps the cause visible. |
| G2 | Over-accepted lines (lost value below zero) get no components and are reported as `over_accepted` in Data Quality. | Brief. |
| G3 | One refused component per line; if a line had several rejection codes they are joined with "+". Component id = `<po_line_id>#<kind>`, so a reviewed sample can name components without database ids. | Simple, stable ids. |
| G4 | Taxonomy, code map and keyword rules live in `config/taxonomy.yaml`, all marked **PROPOSAL**. NEAR_EXPIRY and SHELF_LIFE map to buyer warehouse unless the batch had less shelf life at delivery than the buyer minimum, then to SuperYou warehouse. | Brief. |
| G5 | Taggers never see rupee values (TagInput has no value field; a test asserts the payload keys). Rupee values in `loss_tag.lost_paise` are copied from the component by the pipeline, not by a tagger. | Brief. |
| G6 | Pipeline Structured → Keyword → LLM, stop at the first result at or above `tagging.confidence_threshold` (0.7). Otherwise store the best attempt with `needs_review = 1`. `scripts/tag.py --tagger X` names the **last** tagger in the chain. Loading data runs Structured + Keyword automatically. | One tag per component; offline by default. |
| G7 | Keyword rules apply only to the component kinds listed in the rule (for example damage rules are not used for "not supplied"). A match is ignored when a negation word is within 3 words before it. Uncertainty words multiply confidence by 0.6. Remarks pointing at two different causes cap confidence at 0.6, so the tag goes to review. | Precision over recall; uncertain tags go to humans. |
| G8 | Remarks used for a component: those naming its SKU, plus PO-level remarks naming no SKU. Remarks naming a different SKU of the same PO are left out. | Remarks are keyed by PO in the source. |
| G9 | All remark text is redacted (`app/redact.py`) before **any** tagger sees it, not only the LLM, so offline and LLM taggers see the same text. Regex redaction is not perfect (documented in the module and README). | Safety layer; consistent evidence. |
| G10 | **LLM tagger.** Provider-agnostic `LLMClient` interface; the shipped provider uses the official `anthropic` Python SDK (optional dependency, imported only when enabled), model `claude-opus-5-5` by default (configurable), low effort, JSON-schema structured output and server-side refusal fallback. It runs only if `tagging.llm_enabled: true` **and** the API key variable is set **and** `--allow-external` is given; otherwise it raises and sends nothing. Output is re-validated locally; evidence that is not a verbatim substring of a sent remark sends the tag to review. Model name and prompt version are stored on every LLM tag. `--dry-run` prints the exact payload and writes nothing. | Brief; data is under NDA. |
| G11 | Re-tagging deletes and replaces only `rule` and `ai` tags; a component with a `human` tag is skipped. **Reloading a workbook clears all tables, including human reviews** (one dataset at a time, I4). Export reviews before reloading. | Re-tagging must never overwrite people; a reload is a different dataset. |

## Review and accuracy (Task 2)

| # | Decision | Why |
|---|---|---|
| V1 | A human decision (confirm, change, mark unknown) sets `method = 'human'`, `status = 'reviewed'`, keeps the original `tagger` (so accuracy by method can still say which tagger proposed it) and writes a `tag_audit` row with old and new values. | Brief; auditability. |
| V2 | Review progress = reviewed items among all tags that ever needed review ("12 of 40 reviewed"). "Rupees waiting" = component value still in status `needs_review`. | Matches the brief's counter. |
| V3 | `read_only_demo` in `settings.yaml` (default false), overridden by `SUPERYOU_READ_ONLY_DEMO`. The Vercel entry point sets it to 1, so POST routes return 403 and the UI shows "Review is disabled on the hosted demo". | Brief. |
| V4 | Gold labels: the generator writes `<workbook>_gold.csv` next to the workbook (in git-ignored `data/`). Only the accuracy code reads it; it is never a workbook sheet or a table. The hosted demo ships a precomputed `deploy/accuracy_report.json` instead. | Brief. |
| V5 | `--hard-remarks` adds paraphrases, typos, Hinglish, two-cause remarks, no-information remarks, misleading remarks, remarks without an SKU prefix, and some DAMAGED rejections whose true owner is the buyer's DC. Remark text uses its own random stream so order data stays stable. The default templated remarks echo their cause and are too easy; the report says so. The hosted demo uses hard remarks. | Honest measurement. |
| V6 | Overall accuracy = owner AND reason both right. Coverage = share of lost rupees whose tag has a known owner AND a known reason. Review rate = share of components with `needs_review = 1`. Counts are shown beside every percentage; classes with fewer than 5 examples are flagged. | Brief. |
| V8 | **Tagger fix (Task 3, A2).** All 21 SuperYou-warehouse losses tagged owner "unknown" were *not supplied* components. Causes: (1) warehouse-shortage shorthand was missing from the keyword rules ("not in bin", "bin khali", "short shipped", "only N picked", "WH had N", "inventory showed stock"); (2) the structured tagger ignored its own signal: dispatched below ordered at the SuperYou warehouse. Fix: added that vocabulary and "awaiting CM supply"-style contract-manufacturer phrases to `taxonomy.yaml`; the *not supplied* default owner is now SuperYou warehouse at confidence 0.65 (below 0.7, so a contract-manufacturer remark overrides it and an unconfirmed tag still goes to review). **Caveat:** part of the gain is the default matching the synthetic majority (70% of synthetic shortfalls are warehouse-owned); re-check on real data. | Requested fix; logged as tuning. |
| V9 | **Labelled coverage set (A3).** The generator adds 96 single-line POs (12 scenarios x 8) so that every owner and every reason, including "unknown", has at least 8 labelled components. Remarks mix English, Devanagari Hindi, Hinglish and shorthand, and include no-information and empty remarks. They use their own random stream; gold labels stay in the separate CSV. Also added generic Devanagari terms to each keyword rule, since remarks may mix Hindi (CLAUDE.md section 8). The small-sample warning is kept. | Brief. |
| V10 | **Evidence rule (A4).** A tag is auto-accepted only if it is at or above the threshold **and** quotes non-empty evidence; otherwise it goes to review. Tests inject a confident tagger with no evidence, and check that no auto tag on synthetic data has empty evidence. | Brief. |

**V8 and V9: tagger before and after (synthetic, hard remarks, seed 7; not evidence of real accuracy)**

| Step | Sample | Overall | Owner | Reason | Review rate | Coverage (rupees) |
|---|---|---|---|---|---|---|
| Before A2 | 78 components | 62.8% (49) | 62.8% (49) | 93.6% (73) | 35.9% (28) | 68.0% |
| After A2 | 78 components | 93.6% (73) | 93.6% (73) | 97.4% (76) | 21.8% (17) | 92.1% |
| A3 coverage set added | 174 components | 88.5% (154) | 88.5% (154) | 96.6% (168) | 21.8% (38) | 91.3% |
| A3 + Devanagari terms | 174 components | 89.7% (156) | 89.7% (156) | 97.1% (169) | 20.1% (35) | 92.4% |

Known weak spots, left as they are: buyer-warehouse owner recall is 56% (damage at the buyer's dock carries the DAMAGED code, which maps to the transporter); contract-manufacturer recall is 69%.

| V7 | **No tuning to gold labels.** First measured run (seed 7): templated remarks 96.2% (75 of 78), hard remarks 62.8% (49 of 78). No taxonomy or tagger change was made after seeing these numbers. One redaction bug (Delhi-style vehicle numbers such as `DL-1C-AB-1234` were missed) was found by a unit test and fixed; it does not affect accuracy. | Brief: log any tuning. |

## Alignment with the problem statement (Task 3, Part B)

| # | Decision | Why |
|---|---|---|
| B1 | **Manufacturer → SuperYou warehouse leg. [ASSUMPTION: confirm with SuperYou]** Three stages run ahead of the existing path: *Manufacturer dispatched*, *In transit to warehouse*, *Received at SuperYou warehouse*. The data is a new optional `inbound` table (migration 003, sheet "Inbound" in `mapping.yaml`): one row per PO line whose stock had to come from the contract manufacturer, with dispatch date, expected receipt date, received date and quantity. Lines served from stock have no row, and the Order screen shows "From stock". A line counts as received when every inbound row for it has arrived. Inbound stages do not affect values or closure. To confirm: whether the warehouse system links receipts to PO lines this way, or only to SKU and batch (then the link would go through `fulfilment.batch`). | The brief says a delivery passes through 7-8 parties starting at the contract manufacturer. |
| B2 | **Risk rule `inbound_late`** (default, not calibrated): stock still on its way from the manufacturer and not dispatched to the buyer, flagged when the expected receipt date has passed or the appointment is within 2 days. The expected receipt date is treated as plan information, known before dispatch. Synthetic generator: 35% of lines are replenished from a synthetic manufacturer before reservation; 60% of "no stock" never-dispatched lines have a receipt that never arrives. | A PO late at this leg must be able to raise a flag. |
| B3 | **Warehouse meaning switch.** The Week screen and its click-through can group and filter by the *SuperYou dispatching warehouse* (default) or the *buyer warehouse* (`warehouse_basis=dispatch\|buyer`). A missing buyer warehouse shows as "Unknown", so every line is counted once. The bridge balances under both, and `reconcile.py` checks both for every week basis. The At risk and Cause screens keep the dispatching warehouse. | Brief: "by warehouse" is ambiguous. |
| B4 | **Read-only warehouse adapter.** `app/warehouse_source.py` defines the abstract `WarehouseSource` (fulfilment, shipment and inbound rows in canonical shape) and a `FileWarehouseSource` stub that reads the synthetic workbook read-only. `ledger.load_workbook(..., warehouse_source=...)` replaces the workbook's warehouse tables with the adapter's. They go through the same validation, and the ledger is unchanged. Tests check that the ledger is identical, the source file is byte-for-byte unchanged, and the interface has no write methods. | A real source can be plugged in without touching the ledger. |
| B5 | API: every request gets its own SQLite connection, closed when the request ends (FastAPI dependency). List endpoints cap results at 500 (`MAX_LIMIT`); totals are still computed over all rows, with `count` and `truncated` reported. | Code-quality rule. |

## Real-data readiness (Task 3, Part C)

| # | Decision | Why |
|---|---|---|
| C1 | **Flat single-sheet exports.** A mapping may point several tables at one sheet (`config/mapping_flat.yaml`). New per-table options: `merge_identical_repeats` (identical repeated rows, such as a header on every line, are merged into the first and reported as `merged_repeats`; rows that differ stay and fail the duplicate checks); `skip_if_blank` (a row with these fields empty is not a record of that table, for example a line row with no GRN); `only_if_source_blank` (a refusal belongs to the rejection table only if the GRN number is empty). "Unmapped column" is judged per sheet across all tables. `reconcile.py` applies the same declared membership rules independently. | Real exports are often flat. |
| C2 | New Data Quality checks: `multiple_grns` (info: several GRNs for one line, summed) and `rejection_without_grn` (info: the line closes as fully rejected). | Visibility. |
| C3 | **Configurable GRN closure** (`settings.yaml grn_closure`). `first_grn` (default, D4): a line closes at its first GRN. `all_grns_within_validity`: a line with GRNs stays open (pending) until it is fully accepted or the PO validity ends, then lost = the gap (closed the day after validity). The value is stored in the dataset metadata; `reconcile.py` and the replay use it; tests cover both modes on the messy workbook. | Open question: several GRNs per PO and partial deliveries. |
| C4 | Messy stress-test workbook (`scripts/generate_messy.py`, synthetic). It plants: a duplicate line with conflicting quantity (first kept); an impossible date and "tbd" (bad_date, treated as missing); a missing PO date (week "Unassigned"); "12 cs", "abc" and "ten" in numeric columns and a negative quantity (row excluded and reported); two GRNs on one line; a refusal with no GRN; a header that disagrees across rows (first kept); an unmapped column; and mixed English and Devanagari remarks. A test proves every data row is either stored or named in Data Quality. Known effect: a fulfilment row on the same source row as an excluded duplicate line still counts towards the kept line's quantities. | Never silently drop a row. |
| C5 | `reconcile.py` now treats non-numeric or fractional GRN and rejection quantities as invalid, as the app does. Before, only negatives were excluded, so a text quantity could have been counted by the reconciler but not by the app. | Found by the messy workbook. |
| C6 | Baseline kit (`docs/baseline-kit/`): an empty `baseline_template.xlsx` (built by `scripts/build_baseline_kit.py`) with formulas for ordered, accepted, pending, lost and a row check, plus SUMIFS summaries by week, channel and both warehouse meanings with "Balances?" and "All keys listed?" checks; `GUIDE.md`; and `COLUMNS_CHECKLIST.md`. The formulas are checked structurally by a test; they were not evaluated in a spreadsheet engine in this environment. | Deliverable 1 is a manual baseline. |

## AI path (Task 3, Part D; optional, off by default)

| # | Decision | Why |
|---|---|---|
| L1 | The LLM tagger can be switched on by the environment flag `SUPERYOU_LLM_TAGGER=1` (or `tagging.llm_enabled: true`). It still also needs the API key variable (except the offline `mock` provider) and `--allow-external`. It only ever receives redacted remark text plus light context (component kind, buyer code, quantities, dates); never values or totals. | Brief. |
| L2 | **NDA gate.** When the loaded dataset is real, the LLM tagger refuses to run unless `SUPERYOU_NDA_CLEARED_FOR_LLM=yes` is set. `--dry-run` stays allowed on real data, because it sends nothing and lets SuperYou inspect the payload. | Synthetic remarks only, unless NDA clearance is explicit. |
| L3 | **No API key was available in this environment, and the `anthropic` SDK is not installed.** The path was built and tested with `MockLLMClient` (provider `mock`), an offline stand-in that quotes the first remark and answers "unknown" at confidence 0.3, so its tags always go to review. `scripts/compare_taggers.py` prints rule-based and LLM accuracy side by side. With the mock it made 35 calls (the components below threshold after the rule-based taggers) and changed no result. **Real LLM accuracy has not been measured.** To measure it: `pip install anthropic`, set the key, `SUPERYOU_LLM_TAGGER=1`, then `python scripts/compare_taggers.py --allow-external` on synthetic data. | Honest reporting. |

## Synthetic data

- Generated by `backend/scripts/generate_synthetic.py` (seed 7): 4 IST weeks (26 Oct to 22 Nov 2026), 3 channels, 5 synthetic buyers, 4 warehouses, 8 buyer DCs, 15 SKUs, about 100 POs and 420 lines. Outcome mix gives about 13% of closed value lost.
- All names carry "Synthetic" / "SYN-". Prices, SKUs and remarks are invented placeholders, not SuperYou data.
- Three harmless data-quality issues are planted so the Data Quality view has content (a header total mismatch, a missing requested delivery date, an unmapped column). `--clean` omits them.
