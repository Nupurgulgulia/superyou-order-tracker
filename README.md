# SuperYou Order Visibility and Lost-Value Tracker

Internal tool that follows every quick-commerce and marketplace purchase order (PO) from dispatch to the buyer's GRN, and explains the gap between value ordered and value accepted.

**Task 1 build (this version):** brand system, Excel ingestion with validation, PO ledger and status trail, status engine, weekly bridge (Raised = Accepted + Pending + Lost), Order and Week screens, Data Quality view. Runs on **synthetic demo data** until SuperYou's Excel arrives. Not yet built: risk flags, AI loss tagging, Cause screen (extension points exist: `app/risk_rules.py`, `app/tagger.py`, `loss_tag` table, `config/rules.yaml`).

## Run it (one command)

Needs Python 3.11 and Node 18+ on Windows PowerShell.

```powershell
.\run.ps1
```

This creates the virtualenv (first run), loads the synthetic dataset if none is loaded, builds the frontend if needed, and serves the app at http://127.0.0.1:8000.

Other modes:

```powershell
.\run.ps1 -Reload
```

```powershell
.\run.ps1 -Test
```

`-Reload` regenerates and reloads the synthetic data. `-Test` runs the unit tests and the reconciliation script.

### Load data manually

From `backend/`, with the virtualenv's Python (`$env:USERPROFILE\.venvs\superyou-tracker\Scripts\python.exe`):

```powershell
python scripts/load.py --synthetic
```

```powershell
python scripts/load.py ..\data\real\orders.xlsx
```

Loading replaces the previous dataset; synthetic and real data are never mixed. Put real files under `data/real/` (git-ignored).

### Frontend dev mode

Run the API (`python -m uvicorn app.api:app --port 8000` in `backend/`) and, in `frontend/`, `npm run dev` (Vite on :5173, proxies `/api`).

## Vercel deployment (synthetic demo)

The hosted demo serves **synthetic data only**. Vercel builds the React app from `frontend/` as static files, and `api/index.py` runs the FastAPI app as a Python function. The function reads the prebuilt database `deploy/synthetic_demo.db` (the only `.db` file that git does not ignore). Settings live in [`vercel.json`](vercel.json), and the function's minimal dependencies are in the root `requirements.txt`.

After changing the generator or the engine, rebuild the demo database (this also runs the reconciliation), then commit it:

```powershell
python backend/scripts/build_demo_db.py
```

Never deploy real SuperYou data: the build script refuses to write anything except synthetic data.

## Plugging in the real Excel

1. Open the workbook and edit [`backend/config/mapping.yaml`](backend/config/mapping.yaml): set each table's `sheet` name and map each real column (left) to the canonical field (right). Do not rename canonical fields.
2. Load it. Any column you did not map shows up as "unmapped" in the Data Quality view, and any missing required column is reported as an error.
3. Run `python scripts/reconcile.py` to confirm the app matches an independent recomputation.

## Tests and reconciliation

- `backend/tests/` covers the status engine, the GRN rule (full, part, none), the bridge identity on every PO line and every week (all three bases), IST week bucketing, the ingestion validator, click-through totals and an API smoke test.
- [`backend/scripts/reconcile.py`](backend/scripts/reconcile.py) recomputes the bridge from raw Excel rows with plain pandas (no app logic imported) and fails on any difference, even one paisa, per line and per week/channel/warehouse.

## Layout

```
run.ps1                 one-command run
backend/
  config/               mapping.yaml, settings.yaml, rules.yaml (empty)
  app/                  ingest, ledger, status_engine, bridge, weeks, api, risk_rules (stub), tagger (stub)
  app/migrations/       SQLite schema
  scripts/              generate_synthetic.py, load.py, reconcile.py
  tests/
frontend/
  src/styles/brand.css  brand tokens (single source of truth)
  src/screens/          WeekScreen, OrderScreen, QualityScreen
data/                   git-ignored: synthetic/, real/, tracker.db
```

## Data handling

Order data is confidential and under NDA. `data/` and all `.xlsx`/`.db` files are git-ignored. The app is read-only over sources and sends nothing to external services. Docs: [`BRAND.md`](BRAND.md), [`DECISIONS.md`](DECISIONS.md), project context in `CLAUDE.md`.
