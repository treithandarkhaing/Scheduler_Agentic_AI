# Scheduler Agent

Full-stack cohort and qualification scheduling platform built with **FastAPI**, **React (Vite)**, and **PostgreSQL**. Preserves deterministic Python scheduling formulas while providing a guided 4-step setup wizard, compliance-formatted exports, and role-based access control.

## Key Features

- **Role-Based Login (`PM` vs `LA`)**
  - **Project Manager (`PM`)**: full access — Control Room, Scheduler Agent wizard, import/edit modules & topics, archive/restore/delete/re-run requests, view & download exports.
  - **Learning Associate (`LA`)**: read-only access — Control Room, view schedules, download full and per-module exports.
- **Control Room**
  - Overview KPIs (`TOTAL SCHEDULE REQUEST`, `Scheduled`, `Needs Review`).
  - Cohort naming with SOC suffix (e.g., `PFSWD-0826`, `ADAP-FDAD-0426`).
  - **Archive / Restore** for `SCHEDULED` cohorts and **Delete (with confirmation)** for `REVIEW_REQUIRED` / `FAILED` drafts.
- **Unified Scheduler Agent Wizard**
  1. **Qualification & Modules**: select/create qualification, view/edit modules (`Order`, `Module Name`, `Duration Days`, `Total Learning Hours`), download/import CSV or Excel.
  2. **Topics Master (Required)**: per-module topic preview, inline edit mode, and template upload.
  3. **Country & Holidays**: country-level public holiday management (shared across qualifications in the same country).
  4. **Schedule Planning**: SOC date, duration (months or days), delivery mode, separate Sync/Async timings & permitted days.
- **Compliance Schedule Viewer & Exports**
  - **Qualification Summary**, **Learning Design** (fit-screen table), individual **Module Tabs** (exact 8 session columns + `Before Next Sync Session` for Async), and **Agent Logs**.
  - **Excel (`.xlsx`)** (`Aptos` titles, `Calibri` body, `Lithan_C2S.png` logo), **PDF (`.pdf`)** (landscape A4 with aspect-preserved logo), and **SMS Import (`.xlsx`)** — full schedule or per-module downloads.

## Project Structure

```text
scheduler_agentic_ai/
├── backend/
│   ├── app/
│   │   ├── agents/        # Intake, Planning, Course/Module, Validation, Orchestrator
│   │   ├── api/           # FastAPI routes
│   │   ├── core/          # Configuration
│   │   ├── db/            # SQLAlchemy models & database session
│   │   ├── schemas/       # Pydantic request schemas
│   │   └── services/      # Scheduling engine, imports, templates, exports
│   ├── requirements.txt
│   └── start_local.py     # Local Uvicorn launcher (reads ../.env)
├── frontend/
│   ├── public/            # Lithan_C2S.png logo
│   ├── src/               # React app (main.jsx, style.css)
│   ├── index.html
│   └── package.json
├── sample_data/           # Sample PFSWD & holiday datasets
├── sql/schema.sql         # PostgreSQL schema
├── docker-compose.yml     # PostgreSQL 17 (host port 5433)
├── .env.example           # Environment template
└── .gitignore
```

## Quick Start (Local Development)

### 1. Configure Environment

```powershell
Copy-Item .env.example .env
# Edit .env to set POSTGRES_PASSWORD, WEBHOOK_SECRET, PM_PASSWORD, and LA_PASSWORD
```

### 2. Start PostgreSQL

```powershell
docker compose up -d postgres
```

> **Note:** `docker-compose.yml` maps PostgreSQL to host port **`5433`**.

### 3. Start Backend API (port `9090`)

```powershell
cd backend
pip install -r requirements.txt
python start_local.py
```

- Swagger Docs: `http://localhost:9090/docs`
- Health Check: `http://localhost:9090/health`

### 4. Start Frontend (port `5173`)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and sign in with the configured `PM` or `LA` credentials.

## Production Build

```powershell
cd frontend
npm run build
```

## GitHub Checklist

- Never commit `.env`, `node_modules/`, `frontend/dist/`, `output/`, or `__pycache__/` (all excluded by `.gitignore`).
- Always override `PM_PASSWORD`, `LA_PASSWORD`, `POSTGRES_PASSWORD`, and `WEBHOOK_SECRET` via `.env` before deploying.
