# Scheduler Agentic AI

Full-stack cohort and qualification scheduling platform built with **FastAPI**, **React (Vite)**, **PostgreSQL / Neon**, and **Groq AI**. Combines deterministic scheduling formulas with a multi-agent orchestration pipeline, JWT-based RBAC (`ADMIN`, `PM`, `LA`), smart CSV/Excel imports, faculty clash detection, PM analytics, and compliance-formatted exports.

> **Complete Project Documentation:** [Google Docs (Technical, Database Design, Testing & User Guide)](https://docs.google.com/document/d/1nE0ze8yKCmfSkciulygGTaOrBTgIsTX2-p79sttY100/edit)

---

## Key Features

### 1. Authentication & Role-Based Access Control (JWT + RBAC)
- PBKDF2-SHA256 password hashing (`260,000` iterations) with HS256 JWT tokens (`Authorization: Bearer` and `?token=` for direct browser downloads).
- **Admin (`ADMIN`)**: full access including the 6-tab **Admin Dashboard** (Users, Qualifications, Modules, Topics, Schedules, Faculty).
- **Project Manager (`PM`)**: Control Room, Scheduler Agent wizard, CSV/Excel imports with preview & duplicate checks, inline editing, Faculty assignment, PM Analytics, and exports.
- **Learning Associate (`LA`)**: read-only access to Control Room, cohort schedule views, and Excel / PDF / SMS / Compliance Bundle downloads.

### 2. Guided 4-Step Scheduler Agent Wizard
1. **Qualification & Modules**: select/create qualifications, edit modules inline, auto-sync `duration_days` from Topics Master, download templates, import CSV/Excel with **Import Preview Modal** (in-file duplicate & DB conflict check) or optional right-side **Smart AI** column mapping.
2. **Topics Master**: per-module tabs with continuous auto-incrementing **Session ID**, **Day**, **Code**, and exact **`Session Mode`** labels (e.g., `KN-Async`, `KN-Sync`, `SK-Async`, `MS-Sync (M)`, `SA-Sync`). Supports inline editing (including `delivery_mode`).
3. **Country & Public Holidays**: country-scoped holidays with composite uniqueness `(holiday_date, country_code)`, multi-country intake selection, Country/Year filters, inline editing for movable holidays, CSV/Excel import, and optional **Groq AI Holiday Lookup by Year**.
4. **Schedule Planning**: readiness summary, SOC date, duration (months or days), delivery mode, separate Sync/Async permitted days and timings.

### 3. Control Room, Faculty & PM Analytics
- **Control Room**: search by cohort/qualification/SOC date, filter by Status/Mode/Country, pagination (`10 / 20 / 50`), archive/restore, delete drafts, and **Regenerate from Topics**.
- **Cohort Schedule Viewer**:
  - **Qualification Summary** with per-row `Excel` / `PDF` / `SMS` export buttons.
  - **Learning Design** hours matrix with inline **Edit Mode** (`PATCH /api/v1/modules/{id}`).
  - **Per-Module Tabs** displaying exact `Session Type - Mode` casing, `Before Next Sync Session` for async sessions, one-click **Lecturer / Mentor Bulk Assign** (All Sync or selected rows), and automatic cross-cohort **Faculty Clash Detection** (`⚠ Clash`).
- **Faculty Directory**: full CRUD plus CSV/Excel bulk import and downloadable template.
- **PM Analytics Dashboard**: Created vs. Intake (SOC) toggle, Year/Archived filters, KPI cards, 12-month bar chart, Qualifications leaderboard, Delivery Mode & Status mix, Country coverage, Faculty pool stats, and clickable **Cohort Timeline (Gantt View)**.

### 4. Compliance Exports
- **Excel (`.xlsx`)**: `Aptos` titles, `Calibri` body, `Lithan_C2S.png` logo (aspect-ratio preserved).
- **PDF (`.pdf`)**: landscape A4 with repeated headers.
- **SMS Import (`.xlsx`)**: exact 20-column format.
- **Compliance Bundle (`.zip`)**: 2-sheet Qualification Summary + Learning Design cover workbook, 2-page cover PDF, plus per-module `Excel/`, `PDF/`, and `SMS_Import/` files.

---

## Architecture & Database Schema

```text
IntakeAgent -> PlanningAgent -> Qualification / Course / Module Agent -> ValidationAgent -> PostgreSQL
```

All 10 normalized tables are defined identically in [sql/schema.sql](sql/schema.sql) and [backend/app/db/models.py](backend/app/db/models.py):
- `qualifications`, `qualification_modules`, `topic_templates`
- `scheduling_requests`, `scheduled_sessions`, `schedule_outputs`
- `holidays` (`UNIQUE(holiday_date, country_code)`), `faculty_members`
- `agent_execution_logs`, `users` (`CHECK role IN ('ADMIN','PM','LA')`)

---

## Project Structure

```text
scheduler_agentic_ai/
├── api/
│   └── index.py           # Vercel Python serverless entrypoint
├── backend/
│   ├── app/
│   │   ├── agents/        # Intake, Planning, Course/Module, Validation, Orchestrator
│   │   ├── api/           # FastAPI REST endpoints (/api/v1)
│   │   ├── core/          # Config & JWT/RBAC security
│   │   ├── db/            # SQLAlchemy 2.0 models & session factory
│   │   ├── schemas/       # Pydantic v2 request/response schemas
│   │   └── services/      # Scheduling engine, Groq AI, imports, templates, exports
│   ├── requirements.txt
│   └── start_local.py     # Local Uvicorn launcher (localhost:9090 -> Postgres :5433)
├── frontend/
│   ├── public/            # Lithan_C2S.png logo
│   ├── src/
│   │   ├── main.jsx               # Main SPA (Login, Control Room, Wizard, Analytics, Faculty)
│   │   ├── AdminDashboard.jsx     # 6-tab Admin CRUD dashboard
│   │   ├── ImportPreviewModal.jsx # Pre-save import preview & duplicate checker
│   │   └── style.css              # Responsive Navy & Gold UI styling
│   ├── index.html
│   └── package.json
├── sample_data/           # Sample PFSWD & holiday datasets
├── sql/schema.sql         # PostgreSQL schema with constraints & indexes
├── docker-compose.yml     # Local PostgreSQL 17 (host port 5433)
├── pyproject.toml         # Vercel FastAPI entrypoint config
├── vercel.json            # Backend-only Vercel deployment config
├── .env.example           # Environment variable template
└── .gitignore
```

---

## Quick Start (Local Development)

### 1. Configure Environment
```powershell
Copy-Item .env.example .env
# Edit .env: set POSTGRES_PASSWORD, WEBHOOK_SECRET, JWT_SECRET, role passwords, and optional GROQ_API_KEY
```

### 2. Start PostgreSQL (port `5433`)
```powershell
docker compose up -d postgres
```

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
Open `http://localhost:5173` and sign in with your configured `Admin`, `PM`, or `LA` credentials.

---

## Separate Deployment on Vercel

Import **`treithandarkhaing/Scheduler_Agentic_AI`** (`main` branch) into **two Vercel projects**:

1. **Backend Project**
   - **Root Directory:** `.` (empty / repo root — uses `api/index.py` and `vercel.json`)
   - **Env Vars:** `DATABASE_URL` (Neon Postgres URL), `JWT_SECRET`, `WEBHOOK_SECRET`, `CORS_ORIGINS` (your Frontend Vercel URL), `GROQ_API_KEY`, `GROQ_MODEL`, optional `ADMIN_*` / `PM_*` / `LA_*` credentials.
   - Verify: `https://<backend-url>/health` returns `{"status":"healthy","database":"connected"}`.
2. **Frontend Project**
   - **Root Directory:** `frontend`
   - **Framework Preset:** `Vite` (`npm install`, `npm run build`, output `dist`)
   - **Env Var:** `VITE_API_URL=https://<backend-url>/api/v1` (no trailing slash).

---

## Environment Variables (`.env.example`)

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL / Neon connection string (auto-normalized to `postgresql+psycopg://`) |
| `POSTGRES_PASSWORD` | Password for local Docker PostgreSQL (`localhost:5433`) |
| `JWT_SECRET` | Secret key used to sign HS256 JWT tokens |
| `WEBHOOK_SECRET` | Shared secret for webhook integrations |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins |
| `VITE_API_URL` | Backend `/api/v1` base URL for frontend |
| `GROQ_API_KEY` | Optional Groq API key for AI column mapping & holiday lookup |
| `GROQ_MODEL` | Groq model ID (default: `openai/gpt-oss-120b`) |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Default Admin seed credentials |
| `PM_USERNAME` / `PM_PASSWORD` | Default PM seed credentials |
| `LA_USERNAME` / `LA_PASSWORD` | Default LA seed credentials |
