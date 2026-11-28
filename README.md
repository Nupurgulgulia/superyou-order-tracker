# SuperYou Order Visibility and Lost-Value Tracker

Internal tool that follows every quick-commerce and marketplace purchase order (PO) from dispatch to the buyer's GRN, flags orders at risk before their appointment date, and explains which owner and reason account for each rupee of lost value.

**Everything runs on clearly labelled synthetic data** until SuperYou's Excel arrives. Nothing calls an external service by default.

| Screen | What it answers |
|---|---|
| **Week** | Raised, Accepted, Pending, Lost by week, channel and warehouse, the "Bridge balances" check, and **Value at risk today** |
| **Order** | Where a PO is now: status path, lines, remarks, **risk flags with evidence**, and where each line's lost value went |
| **At risk** | Worklist of open lines flagged late or short, largest value first, then soonest appointment |
| **Cause** | Lost value by owner and reason (Pareto and owner-by-reason matrix), the "Cause totals balance" check, the **Review** queue and the **Accuracy** report |
| **Data quality** | Every problem found while loading; nothing is dropped silently |

Every figure clicks through to POs, lines and the source file, sheet and row.

## Run it (one command)

Needs Python 3.11 and Node 18+ on Windows PowerShell.

```powershell
.\run.ps1
```

The script creates the virtualenv on first run, loads synthetic data if none is loaded, builds the frontend if needed, and serves the app at http://127.0.0.1:8000.

```powershell
.\run.ps1 -Reload
```

```powershell
.\run.ps1 -Test
```

`-Reload` regenerates and reloads the synthetic data. `-Test` runs the backend tests, the reconciliation, the risk replay, the accuracy report, an LLM dry run and the frontend tests.

### Load data manually

From `backend/`, with the virtualenv's Python (`$env:USERPROFILE\.venvs\superyou-tracker\Scripts\python.exe`):

```powershell
python scripts/load.py --synthetic
```

```powershell
python scripts/load.py --synthetic --hard-remarks
```

```powershell
python scripts/load.py ..\data\real\orders.xlsx
```

Loading replaces the previous dataset (synthetic and real data are never mixed) and computes risk flags, loss components and offline tags. **It also clears human reviews**, so export them first. The default synthetic remarks are templated and too easy for an accuracy test; `--hard-remarks` makes them realistic.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/reconcile.py` | Recomputes the bridge from raw Excel with plain pandas and fails on any difference, even one paisa. Covers every week basis, channel, and both warehouse meanings (SuperYou dispatching and buyer) |
| `scripts/load.py --messy` | Loads the messy flat stress-test workbook (`generate_messy.py`, mapping `mapping_flat.yaml`). Add `--grn-closure first_grn\|all_grns_within_validity` to switch the closure rule |
| `scripts/compare_taggers.py` | Rule-based vs LLM tagger accuracy side by side on synthetic data (`--mock` uses an offline stand-in that is not a model) |
| `scripts/build_baseline_kit.py` | Rebuilds the empty manual-baseline template in `docs/baseline-kit/` |
| `scripts/e2e_setup.py` | Fresh copy of the demo database and its gold labels for the end-to-end tests |
| `scripts/replay_risk.py` | Replays risk flags day by day using only facts known on each day; reports recall, precision, median lead time, and rupees flagged vs rupees later lost |
| `scripts/tag.py` | Re-tags loss components. `--tagger structured\|keyword\|llm` names the last tagger in the chain. Human tags are never overwritten |
| `scripts/accuracy.py` | Accuracy against a reviewed sample (`--sample path.csv`; template in [`docs/reviewed_sample_template.csv`](docs/reviewed_sample_template.csv)) |
| `scripts/build_demo_db.py` | Rebuilds the synthetic database and reports for the hosted demo |

## Risk rules

The seven rules live in [`backend/config/rules.yaml`](backend/config/rules.yaml). **Every threshold is a default, not calibrated.** The UI says so until `calibrated: true` is set after tuning on real data. Only open lines are flagged. Each flag stores the rule, a plain-language reason and the value at risk (the line's pending value).

## Loss causes and the taggers

- **Rupees come from rules.** Each closed line's lost value is split into components: cancelled or expired before dispatch, not supplied, refused at buyer (with the buyer's code), and an unexplained residual. The components always sum to the lost value.
- **Taggers only choose the owner and the reason**, from the taxonomy in [`backend/config/taxonomy.yaml`](backend/config/taxonomy.yaml), which is a PROPOSAL until SuperYou confirms it. The chain is Structured (codes and kinds), then Keyword (rules including Hinglish shorthand), then LLM (disabled). It stops at the first tag with confidence of 0.7 or more; anything below goes to review.
- **Redaction.** [`app/redact.py`](backend/app/redact.py) removes organisation names, emails, Indian phone numbers, vehicle numbers, long IDs and titled person names before any tagger sees a remark. Regex redaction is not perfect.

### The LLM tagger is off

It runs only if all of these are true:

1. `SUPERYOU_LLM_TAGGER=1` is set, or `tagging.llm_enabled: true` in [`backend/config/settings.yaml`](backend/config/settings.yaml)
2. The API key variable (`ANTHROPIC_API_KEY` by default) is set
3. The run is started with `--allow-external`
4. If the loaded data is **real**: `SUPERYOU_NDA_CLEARED_FOR_LLM=yes` is set (synthetic remarks need no clearance)

Otherwise it raises an error and sends nothing. No API key was available when this was built, so the path is tested with an offline mock; real LLM accuracy has not been measured. Confirm what the NDA allows before enabling it. To see exactly what would be sent (no rupee values, redacted text, nothing written), run this from `backend/`:

```powershell
python scripts/tag.py --tagger llm --dry-run
```

The shipped provider uses the official `anthropic` Python SDK. It is not installed by default: run `pip install anthropic` before enabling the LLM tagger. Other providers plug in through the `LLMClient` interface in [`app/tagger.py`](backend/app/tagger.py).

## Review and accuracy

- **Review** (Cause → Review): remark with the evidence highlighted; confirm, change or mark unknown; keyboard shortcuts C, E, U, J and K; a "12 of 40 reviewed" counter; rupees waiting. Decisions are stored as human tags, never overwritten by re-tagging, and audited in `tag_audit`.
- **Accuracy** (Cause → Accuracy): overall and rupee-weighted accuracy, per-owner and per-reason precision, recall and F1, confusion matrices, coverage, review rate, and accuracy by method. Counts sit beside every percentage. There is no target; the report shows what was measured. On synthetic data it says plainly that this is **not evidence of real accuracy**.

## Vercel deployment (synthetic demo)

The hosted demo serves **synthetic data only** and is **read-only**: review is disabled. Vercel builds the React app from `frontend/` as static files, and `api/index.py` runs the FastAPI app as a Python function with only FastAPI and PyYAML installed (root `requirements.txt`). The function reads `deploy/synthetic_demo.db` plus precomputed `deploy/accuracy_report.json` and `deploy/risk_replay.json`. Rebuild all three with `python backend/scripts/build_demo_db.py`. The script runs the reconciliation and refuses to write anything except synthetic data.

## End-to-end tests and screenshots

Playwright tests (`frontend/e2e/`) load the built app against a fresh copy of the synthetic demo database. They check:

- Week figures equal the API, and the bridge balances;
- every headline figure's PO list sums to that figure;
- the Order screen's status path, lines, remarks, risk flags and evidence;
- the At risk ordering;
- Cause totals equal Week lost value;
- a review action changes a tag and updates the accuracy report;
- the planted Data Quality issues;
- the synthetic badge on every screen;
- keyboard navigation.

From `frontend/` (build first):

```powershell
npm run build
```

```powershell
$env:PYTHON = "$env:USERPROFILE\.venvs\superyou-tracker\Scripts\python.exe"; npm run e2e
```

`$env:SCREENSHOTS = "1"; npm run screenshots` refreshes [`docs/screenshots/`](docs/screenshots/) at desktop (1280 px) and tablet (768 px) width. It fails if any screen scrolls sideways.

## Manufacturer leg, warehouse switch and warehouse adapter

- **Manufacturer leg.** The Order screen shows three stages ahead of the outbound path: *Manufacturer dispatched*, *In transit to warehouse*, *Received at SuperYou warehouse*. They come from the optional `Inbound` sheet. These stages are an assumption to confirm with SuperYou. A line stuck at this leg raises the `inbound_late` risk flag.
- **Warehouse switch.** On the Week screen, choose whether "warehouse" means the SuperYou dispatching warehouse or the buyer warehouse. The bridge balances, and reconciles, under both.
- **Warehouse adapter.** [`app/warehouse_source.py`](backend/app/warehouse_source.py) is a read-only adapter interface plus a file stub. A real warehouse system plugs in through `load_workbook(..., warehouse_source=...)` without touching the ledger.

## Real-data readiness

- **Flat exports.** Single-sheet exports load through a mapping variant such as [`config/mapping_flat.yaml`](backend/config/mapping_flat.yaml). Repeated header rows are merged and reported; rows that differ fail the duplicate checks.
- **Closure rule.** `settings.yaml grn_closure` picks `first_grn` (default) or `all_grns_within_validity`.
- **Baseline kit.** [`docs/baseline-kit/`](docs/baseline-kit/) holds an empty formula template, a step-by-step guide to the manual four-week baseline, and the checklist of columns to confirm with SuperYou.

## CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) has three jobs:

- **backend:** the unit tests; the messy workbook reconciled under both closure rules; synthetic data with hard remarks; the reconciliation, risk replay and accuracy report; the mock tagger comparison; and a check that the LLM tagger refuses to run when it is not enabled.
- **frontend:** the unit tests and the build.
- **e2e:** the Playwright tests against the built app.

## Plugging in the real Excel

See "What changes when real data arrives" in [`CLAUDE.md`](CLAUDE.md) (build snapshot). In short:

1. Map the columns in [`backend/config/mapping.yaml`](backend/config/mapping.yaml).
2. Load the file.
3. Run `reconcile.py`.
4. Calibrate `rules.yaml` with `replay_risk.py`.
5. Confirm `taxonomy.yaml` with SuperYou.
6. Measure accuracy on SuperYou's reviewed sample.

## Layout

```
run.ps1                  one-command run and test
api/index.py             Vercel entry point (synthetic, read-only)
backend/
  config/                mapping.yaml, settings.yaml, rules.yaml, taxonomy.yaml
  app/                   ingest, ledger, status_engine, bridge, weeks, risk_rules, components,
                         tagger, tagging, redact, cause, accuracy, api
  app/migrations/        001 schema, 002 risk flags / loss components / tags / audit
  scripts/               generate_synthetic, load, reconcile, replay_risk, tag, accuracy, build_demo_db
  tests/
frontend/
  src/styles/brand.css   brand tokens (single source of truth)
  src/screens/           Week, Order, Risk, Cause, Quality
  src/logic.ts           pure UI logic (Vitest)
docs/                    reviewed_sample_template.csv
deploy/                  synthetic demo database and precomputed reports
data/                    git-ignored: synthetic/, real/, tracker.db, gold labels
```

## Data handling

Order data is confidential and under NDA. `data/` and all `.xlsx` and `.db` files are git-ignored, except the synthetic demo database. The app is read-only over sources; its only writes are review decisions on its own tables. It sends nothing to external services unless the LLM tagger is explicitly enabled as described above. Docs: [`BRAND.md`](BRAND.md), [`DECISIONS.md`](DECISIONS.md), project context and build snapshot in [`CLAUDE.md`](CLAUDE.md).
