# BriefReady
Don't just ask. Let the client choose.
Team InnvoCode, students of IIT Patna.

## Start here: open your folder and read its README

| Member | Role | Your folders | Your guide |
|---|---|---|---|
| Avni Rai (Team Lead) | Frontend | `frontend/` (except `src/features/brief/`) | `frontend/README.md` |
| Mayank Anand | Backend | `backend/` | `backend/README.md` |
| Hariom Chandra Tripathi | AI | `ai/` | `ai/README.md` |
| Nidhi Rai | Product & QA | `frontend/src/features/brief/`, `qa/` | `qa/README.md` |

Shared by everyone: `contracts/` (data shapes) and `docs/`.

## How the parts connect

    frontend  --HTTP-->  backend/app/api  -->  services  -->  ai (suggests points and cards)
                                                   |
                                                   +------->  domain (evidence gate decides status)
                                                   +------->  db (PostgreSQL)

The AI only suggests. Only `backend/app/domain/` may mark a point Confirmed.

## Run it
Backend (Python 3.11 or newer). SQLite is the zero-setup local default:

    cd backend
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1  # Windows PowerShell
    pip install -r requirements.txt
    uvicorn app.main:app --reload  # http://localhost:8000/health

The Vite dev server proxies `/api` to port 8000. Start it in a second terminal:

    cd frontend
    npm install
    npm run dev                    # http://localhost:5173

To use the included PostgreSQL service, run `docker compose up -d` from the repository root, then set `DATABASE_URL` before starting the backend:

    $env:DATABASE_URL = "postgresql+psycopg://briefready:change-me@localhost:5432/briefready"

The optional AI extractor uses `BRIEFREADY_LLM_API_KEY`; without it, BriefReady uses its rules fallback. `BRIEFREADY_LLM_BASE_URL` and `BRIEFREADY_LLM_MODEL` can select an OpenAI-compatible endpoint and model.

## Verify it
From the repository root in PowerShell:

    $env:PYTHONPATH = "backend;ai"
    python -m pytest -q -c backend/pytest.ini backend/tests ai/tests
    python qa/evaluate.py

The evaluator measures only the 41 made-up requests in `qa/test-requests/`; it is not a real-world accuracy claim. Owner and client tokens are held in browser session state and only hashes are stored by the backend. The default in-memory rate limiter is intended for a single local process, not a multi-worker public deployment.

## Build order
| Stage | What | Who |
|---|---|---|
| 1 | Gate & Tests | Mayank, Nidhi |
| 2 | Paste & Review | Avni, Hariom, Mayank |
| 3 | Brief & Edit | Nidhi |
| 4 | Choice Cards | Hariom, Avni |
| 5 | Answer Link | Mayank, Avni |
| 6 | Proof Receipts | Mayank, Hariom |
| 7 | Test & Evaluate | Nidhi, everyone |

Git rules are in `CONTRIBUTING.md`.
