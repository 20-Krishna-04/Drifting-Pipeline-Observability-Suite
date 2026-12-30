<div align="center">

# Drifting-Pipeline Observability Suite

**Automated detection of silent data failures, schema mutations, null spikes, volume anomalies, and statistical feature drift for data & ML pipelines.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=0B1120)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0%2B-D71F00)](https://www.sqlalchemy.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)

<br />

![Dashboard Preview](./docs/dashboard-preview.png)

</div>

---

## Problem Statement & Solution Overview

### The Silent Data Failure Problem
Modern ETL and ML pipelines rarely fail loudly. More often, they **exit with code `0`** while quietly ingesting:
- Dropped or renamed upstream columns
- Unexpected `dtype` mutations
- Spikes in `NULL` / `NaN` values from broken joins or API timeouts
- Severe batch volume drops
- Unannounced unit shifts (e.g., USD → INR) and category skew that degrade downstream models

### How This Suite Solves It
The **Drifting-Pipeline Observability Suite** acts as an automated data quality and statistical drift gatekeeper. Every incoming batch (CSV upload or JSON payload) is profiled against an active statistical baseline (`Baseline` v1, v2, …) to evaluate schema integrity, null rates, batch volume, and distribution drift. Anomalies are persisted as triaged `Incident` records mapped to downstream assets, optionally dispatched to an outbound alert webhook (`ALERT_WEBHOOK_URL`), and surfaced in an interactive dark-mode React dashboard.

---

## Key Features

- **Contract & Schema Guard (`backend/engine/schema_guard.py`)**
  - Detects missing columns, newly added columns, and `dtype` mismatches against the active baseline `schema_json`.
  - Flags batch volume anomalies when incoming row counts drop to **50% or less** of the baseline daily mean (`VOLUME_ANOMALY`).
- **Statistical Drift Engine (`backend/engine/drift_math.py`)**
  - **Numeric features:** Population Stability Index (PSI) with `1e-6` epsilon smoothing over 10-quantile baseline bins (`-inf` / `+inf` outer bounds) plus two-sample Kolmogorov–Smirnov (KS) p-values via `scipy.stats.ks_2samp`.
  - **Categorical features:** Jensen–Shannon (JS) divergence (`base=2.0`, squared JS distance in `[0, 1]`) and PSI aligned over the union of baseline and incoming categories.
  - Unified severity classification: `OK`, `WARN`, and `CRITICAL`.
- **30-Day Chaos Simulator (`backend/engine/chaos_simulator.py`)**
  - Generates 30 realistic daily e-commerce transaction batches (`order_id`, `amount_usd`, `user_age`, `category`, `region`, `payment_method`) with 1,500–2,000 rows/day.
  - **Days 1–7:** Clean reference data aggregated automatically to build Baseline v1.
  - **Days 8–30:** Monitored batches with controlled fault injection:
    - **Day 10:** Drops `region` column (`SCHEMA_BREAK`)
    - **Day 15:** Injects 38% `NaN` values into `user_age` (`NULL_SPIKE`)
    - **Day 20:** Multiplies `amount_usd` by `83` to simulate a USD → INR unit shift (`FEATURE_DRIFT`)
    - **Day 25:** Drops batch volume to `350` rows (`VOLUME_ANOMALY`)
    - **Day 28:** Skews `category` distribution to 88% `Electronics` (`FEATURE_DRIFT`)
- **Interactive React Observability Dashboard (`frontend/`)**
  - Top control bar with pipeline selector, **Run 30-Day Chaos Demo** trigger, and **Upload Batch CSV** modal.
  - KPI summary cards for pipeline status, total runs monitored, active incidents, and average profiling latency (ms).
  - Tabbed Recharts timeline for **Max PSI Score** (with dashed `WARN 0.10` and `CRITICAL 0.25` reference lines) and **Batch Row Count**.
  - **Run Deep-Dive Inspector** with schema diff banner, sortable feature metrics table, side-by-side **Baseline vs. Current** overlay histograms, and one-click **Approve Re-Baseline**.
  - **Incident Triage Panel** displaying failure types, affected downstream assets, run jump-links, and one-click **Resolve** actions.

---

## System Architecture

```mermaid
flowchart LR
    A["Chaos Data Producer /<br/>CSV & JSON Ingest"] --> B["FastAPI REST Layer<br/>(backend/main.py)"]
    B --> C["Profiling & Drift Engine<br/>(schema_guard · baseline_builder · drift_math)"]
    C --> D["SQLAlchemy Metadata Store<br/>(SQLite / PostgreSQL)"]
    C --> E["Alert Webhook<br/>(ALERT_WEBHOOK_URL)"]
    D --> B
    B --> F["React + TypeScript +<br/>Recharts Dashboard<br/>(localhost:5173)"]
```

---

## Tech Stack

| Layer | Technologies | Purpose |
| --- | --- | --- |
| **Backend API** | Python 3.11+, FastAPI `>=0.115.0`, Uvicorn `[standard] >=0.30.0`, Pydantic `>=2.7.0`, `python-multipart >=0.0.9` | Async REST API, CSV/JSON ingestion, CORS, OpenAPI docs |
| **Drift & Data Engine** | pandas `>=2.2.0`, NumPy `>=1.26.0`, SciPy `>=1.13.0` | Quantile binning, schema diffs, PSI, KS 2-sample test, JS divergence |
| **Persistence** | SQLAlchemy `>=2.0.0`, SQLite (default), PostgreSQL-ready via `DATABASE_URL` | Stores pipelines, baselines, runs, feature metrics, and incidents |
| **Alerting / HTTP** | httpx `>=0.27.0` | Outbound JSON alert webhook dispatch on `WARN` / `CRITICAL` runs |
| **Frontend UI** | React `^18.3.1`, TypeScript `^5.7.2`, Vite `^6.0.3`, Tailwind CSS `^3.4.16` | Dark-mode observability interface and responsive layout |
| **Visualizations & Icons** | Recharts `^2.15.0`, Lucide React `^0.468.0` | PSI/volume timelines, grouped overlay histograms, status icons |
| **Testing & Containers** | pytest `>=8.0.0`, k6 (`tests/load_test.js`), Docker, Docker Compose, Nginx | Unit/fault verification, ingestion load benchmarking, deployment |

---

## Mathematical & Threshold Reference

All statistical calculations and severity rules are implemented in [`backend/engine/drift_math.py`](backend/engine/drift_math.py).

### Population Stability Index (PSI)
Each numeric feature is binned using 10-quantile edges from the active baseline with `-inf` / `+inf` outer bounds. Probabilities are clipped with $\varepsilon = 10^{-6}$ smoothing and re-normalized before computing:

$$\text{PSI} = \sum_{i=1}^{B} \left(p_i^{\text{actual}} - p_i^{\text{expected}}\right) \cdot \ln\left(\frac{p_i^{\text{actual}}}{p_i^{\text{expected}}}\right)$$

For categorical features, **Jensen–Shannon divergence** is computed over the union of baseline and current categories as the squared JS distance (`scipy.spatial.distance.jensenshannon(..., base=2.0) ** 2`), alongside PSI.

### Severity Rules

| Level | Trigger Conditions |
| --- | --- |
| **`CRITICAL`** | Any schema break (missing column or dtype mismatch), batch row count `<= 50%` of baseline mean, `null_rate > 0.20` (20%), `PSI >= 0.25`, or `JS divergence >= 0.25` |
| **`WARN`** | `null_rate > 0.05` (5%), `0.10 <= PSI < 0.25`, or `0.10 <= JS divergence < 0.25` |
| **`OK`** | None of the above thresholds breached |

---

## Project Directory Structure

```text
Drifting-Pipeline-Observability-Suite/
├── backend/
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── baseline_builder.py   # 10-quantile binning, frequency maps & schema signature
│   │   ├── chaos_simulator.py    # 30-day e-commerce batch generator with fault injection
│   │   ├── drift_math.py         # PSI, KS 2-sample test, JS divergence & severity rules
│   │   └── schema_guard.py       # Missing/added column & dtype mismatch detection
│   ├── __init__.py
│   ├── database.py               # SQLAlchemy engine & session setup (DATABASE_URL)
│   ├── Dockerfile                # Python 3.11-slim FastAPI container
│   ├── main.py                   # FastAPI routes, CORS, auto-init & auto-seed lifespan
│   ├── models.py                 # Pipeline, Baseline, PipelineRun, FeatureMetric, Incident
│   ├── requirements.txt          # Backend Python dependencies
│   └── services.py               # Profiling orchestration, seeding, rebaseline & webhook
├── frontend/
│   ├── src/
│   │   ├── api.ts                # Typed API client (VITE_API_BASE_URL)
│   │   ├── App.tsx               # Main observability dashboard UI
│   │   ├── index.css             # Tailwind base styles & dark theme defaults
│   │   ├── main.tsx              # React entrypoint
│   │   └── types.ts              # Shared TypeScript interfaces
│   ├── Dockerfile                # Multi-stage Node 20 build -> Nginx static server
│   ├── index.html                # HTML shell (dark class enabled)
│   ├── package.json              # Frontend dependencies & Vite scripts
│   ├── postcss.config.js         # PostCSS config
│   ├── tailwind.config.js        # Tailwind config
│   ├── tsconfig.json             # TypeScript config
│   └── vite.config.ts            # Vite dev server (port 5173) & /api proxy to :8000
├── tests/
│   ├── load_test.js              # k6 load test for POST /api/v1/ingest/{pipeline_id}
│   └── test_drift_engine.py      # pytest suite for clean baseline & Days 10/15/20/25/28 faults
├── docker-compose.yml            # Full-stack Compose setup (backend :8000, frontend :5173)
└── README.md                     # Project documentation
```

---

## Quick Start & Installation Guide

> **Auto-Seeding:** On first startup, the backend automatically creates all SQLite tables (`backend/observability.db`) and seeds the `ecommerce_orders_etl` 30-day chaos demo if the database is empty, so the dashboard opens with populated charts and incidents immediately.

### Option A: Docker Compose

```bash
docker compose up --build
```

- **Frontend Dashboard:** `http://localhost:5173`
- **Backend API & Swagger Docs:** `http://localhost:8000/docs`
- **Optional Webhook:** Set `ALERT_WEBHOOK_URL` in your environment before running Compose.

### Option B: Local Development

#### 1. Backend (Port `8000`)

```bash
python -m venv .venv
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000
```

#### 2. Frontend (Port `5173`)

```bash
cd frontend
npm install
npm run dev
```

Vite proxies `/api` requests directly to `http://localhost:8000` (configurable via `VITE_API_BASE_URL`).

---

## API Endpoints Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check returning `{"status": "ok"}` |
| `POST` | `/api/v1/seed-demo` | Resets and seeds the 30-day `ecommerce_orders_etl` demo pipeline |
| `GET` | `/api/v1/pipelines` | Lists all pipelines with latest status, row count, avg latency, active baseline version, and open incident count |
| `GET` | `/api/v1/pipelines/{pipeline_id}/runs` | Returns chronological run history with `max_psi`, `row_count`, `status`, and `incident_count` for timeline charting |
| `GET` | `/api/v1/pipelines/{pipeline_id}/incidents` | Returns all incidents for a pipeline (open incidents first, newest first) |
| `GET` | `/api/v1/runs/{run_id}` | Returns full run details, schema diffs, per-column metrics, baseline/current histogram arrays, and run incidents |
| `POST` | `/api/v1/ingest/{pipeline_id}` | Accepts a CSV file upload or JSON records batch, profiles drift, persists results, and dispatches `ALERT_WEBHOOK_URL` on `WARN`/`CRITICAL` |
| `POST` | `/api/v1/pipelines/{pipeline_id}/rebaseline/{run_id}` | Promotes a run's distribution to become the new active baseline (`version + 1`) |
| `PATCH` | `/api/v1/incidents/{incident_id}/resolve` | Marks an incident as resolved |

---

## Testing & Performance Benchmarks

### Unit & Fault-Injection Tests (`pytest`)

Verifies that clean batches score `PSI < 0.05` (`OK`) with zero incidents, and that the injected faults on Days 10 (`SCHEMA_BREAK`), 15 (`NULL_SPIKE`), 20 (`FEATURE_DRIFT`), 25 (`VOLUME_ANOMALY`), and 28 (`FEATURE_DRIFT`) are accurately flagged as `CRITICAL`:

```bash
pytest tests/test_drift_engine.py -v
```

### Load Testing (`k6`)

Benchmarks `POST /api/v1/ingest/{pipeline_id}` with 250-row JSON batches ramping up to 10 virtual users:

```bash
k6 run tests/load_test.js -e BASE_URL=http://localhost:8000 -e PIPELINE_ID=1
```

### Benchmark Results Template

| Metric | Target Threshold | Measured Result | Environment |
| --- | --- | --- | --- |
| **p95 Profiling Latency** | `< 500 ms` | `_TBD_` | Local SQLite / 10 VUs |
| **Throughput** | `_TBD_ rows/sec` | `_TBD_` | 250 rows/request |
| **HTTP Error Rate** | `< 1%` | `_TBD_` | `tests/load_test.js` |
| **Fault-Detection Recall** | `100% (5/5 injected faults)` | `_TBD_` | `tests/test_drift_engine.py` |

---

## Future Roadmap

- **Apache Kafka / Streaming Consumer:** Continuous micro-batch ingestion for real-time event streams alongside batch CSV/JSON uploads.
- **Slack & PagerDuty Integrations:** Native notification adapters and incident routing policies built on top of `ALERT_WEBHOOK_URL`.
- **PostgreSQL Connection Pooling:** Production Helm/Compose templates with PgBouncer/SQLAlchemy pool tuning for multi-tenant workloads.
- **Automated Rolling-Window Re-Baselining:** Scheduled baseline drift reviews and optional auto-promotion after seasonal shifts.

---

## License

This project is licensed under the **MIT License**.
