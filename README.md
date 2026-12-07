# DataPulse — AI-Powered Data Analytics, Machine Learning & Forecasting Workbench

DataPulse is a full-stack analytics, machine learning, forecasting, and safe natural-language analytics platform built with **React + Vite**, **FastAPI + SQLAlchemy**, **Pandas + NumPy + Scikit-learn + Statsmodels**, **PostgreSQL**, and **Google Gemini API**.

## Architecture Highlights
- **Python Computes, Gemini Explains:** All descriptive statistics, ML pipelines, forecasts, and NL aggregations run deterministically in Python/Pandas/Scikit-learn/Statsmodels. Gemini only parses questions into a strict Pydantic JSON plan (`AnalyticalPlan`) and explains verified calculated numbers.
- **Zero Data Leakage & Immutability:** Original datasets are preserved as immutable `v1` files (`dataset_versions`); ML preprocessing (`ColumnTransformer`) fits strictly inside `Pipeline` after `train_test_split`.
- **Security Controls:** Argon2 password hashing, JWT `token_version` server-side revocation on logout, per-user dataset/run/forecast/report ownership enforcement, chunked upload size caps (`MAX_UPLOAD_SIZE_MB`), `.xlsx` zip-bomb uncompressed size limits, CSV formula-injection neutralization, sliding-window rate limiting, and security response headers.

## Tested System Limits
- **Upload Size:** `100 MB` default (`MAX_UPLOAD_SIZE_MB`), `.xlsx` uncompressed archive limit `500 MB`
- **Dataset Dimensions:** `250,000,000` rows × `500,000` columns max (`MAX_ROWS`, `MAX_COLUMNS`)
- **ML Training Cap:** `50,000` rows sampled deterministically when exceeded (`MAX_ML_ROWS`)
- **NL Query Output Cap:** `50` rows max per query response

---

## Local Development Setup

### 1. Backend (FastAPI + PostgreSQL)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Edit `backend\.env`:
- Set `DATABASE_URL=postgresql+psycopg://postgres:<password>@localhost:5432/datapulse`
- Set `GEMINI_API_KEY=<your-google-gemini-api-key>` (required only for Phase 5 AI Assistant calls)
- Set a strong random `JWT_SECRET_KEY`

Run migrations and start the API:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm.cmd install
copy .env.example .env
npm.cmd run dev
```

---

## Running Automated Tests

```powershell
# Backend (from repo root)
$env:PYTHONPATH="backend"; backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Frontend (from repo root)
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
```

---

## Production Deployment (Render + Vercel)

### Local vs. Production Differences
| Concern | Local Development | Production |
| :--- | :--- | :--- |
| **File Storage** | `./storage` on local disk | Persistent mounted disk (`/var/data/storage` on Render) |
| **JWT Secret** | Dev fallback allowed when `ENVIRONMENT=development` | Enforced >= 32-char secret when `ENVIRONMENT=production` |
| **API Docs (`/docs`)** | Enabled | Disabled automatically when `ENVIRONMENT=production` |
| **CORS Origins** | `http://localhost:5173` | Exact Vercel production origin (`https://<app>.vercel.app`) |
| **Rate Limiting** | In-process per-IP sliding window | Same (or upgrade to shared store if scaling >1 replica) |

### Backend on Render (`render.yaml`)
- Deploy via [render.yaml](render.yaml) using [backend/Dockerfile](backend/Dockerfile).
- Ensure `DATABASE_URL` uses the `postgresql+psycopg://` scheme if your Render connection string starts with `postgresql://`.
- Set `CORS_ORIGINS` to your Vercel URL and `GEMINI_API_KEY` as a secret env var.
- Persistent Disk mounts at `/var/data/storage` so uploaded datasets, `.joblib` model artifacts, and generated reports survive deploys.

### Frontend on Vercel (`frontend/vercel.json`)
- Root Directory: `frontend`
- Build Command: `npm run build`
- Output Directory: `dist`
- Environment Variable: `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`
- Never place `GEMINI_API_KEY`, `JWT_SECRET_KEY`, or `DATABASE_URL` in `VITE_*` variables.

---

## Backup, Recovery & Data Retention
- **PostgreSQL Backups:** Enable automated daily snapshots on Render Postgres (or schedule `pg_dump --format=custom --no-owner "$DATABASE_URL" > datapulse_backup.dump` before schema migrations). Restore with `pg_restore --clean --if-exists -d "$DATABASE_URL" datapulse_backup.dump`.
- **Persistent Disk Backups:** Snapshot the Render `/var/data/storage` volume alongside database backups so dataset files, `.joblib` model artifacts, and generated reports stay synchronized with metadata rows.
- **Data Retention & Deletion:** Original uploaded files remain immutable in `dataset_versions (v1)`. Deleting a dataset via `DELETE /api/v1/datasets/{dataset_id}` cascades database records and removes all associated dataset versions, `.joblib` artifacts, and report files from disk immediately.

## Local Live Verification Commands (PostgreSQL & Gemini)
```powershell
# 1. Verify Alembic migrations & pytest against live PostgreSQL
$env:DATABASE_URL="postgresql+psycopg://postgres:<password>@localhost:5432/datapulse"
$env:TEST_DATABASE_URL="postgresql+psycopg://postgres:<password>@localhost:5432/datapulse_test"
$env:PYTHONPATH="backend"
backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# 2. Verify live Gemini NL Analytics (with GEMINI_API_KEY set in backend\.env)
# Start backend, login via /api/v1/auth/login, upload a CSV, and POST /api/v1/analytics/ask
```
