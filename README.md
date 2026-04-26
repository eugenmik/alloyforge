# AlloyForge — Heat-Resistant Alloy Design Assistant

**MVP version 0.1.0** — for personal use and client demos.

AlloyForge is a research tool for metallurgical engineers designing heat-resistant nickel-, cobalt-, and iron-based superalloys. It combines a fast PHACOMP / d-electrons screening engine, a curated reference database of 40 commercial alloys, a cost calculator, and a RAG-powered chat over a knowledge base of 6 OCR-processed metallurgy textbooks.

## Architecture

```
┌─────────────┐         ┌─────────────┐         ┌──────────────┐
│   NiceGUI   │ ──HTTP─→│   FastAPI   │ ──SQL──→│  PostgreSQL  │
│  (port 8080)│         │  (port 8000)│         │  + pgvector  │
└─────────────┘         └─────────────┘         └──────────────┘
                              │
                              ├──→ DeepSeek API (LLM)
                              └──→ bge-m3 (local embeddings)
```

- **Backend (FastAPI)** — REST API for PHACOMP, alloy DB, cost, recommendation, RAG
- **UI (NiceGUI)** — 5-page interactive interface (composition checker, Bo-Md diagram, alloy DB browser, design recommender, RAG chat)
- **PostgreSQL + pgvector** — relational DB for alloys/elements + vector store for chunks
- **bge-m3** — multilingual (RU/EN) embeddings (CPU, ~2GB)
- **DeepSeek API** — LLM for RAG answers and trade-off analysis

## Prerequisites

- Python 3.12 (3.11 also works)
- Docker + Docker Compose (for production-style local run and VPS deploy)
- DeepSeek API key (https://platform.deepseek.com/api_keys)
- ~5GB disk space (PostgreSQL data + bge-m3 model + Docker images)

---

## Quick start (local, in venv — no Docker)

For development and testing PHACOMP without the full stack:

```bash
cd alloyforge
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip

# Install backend deps
pip install -r backend/requirements.txt

# Run PHACOMP validation (no DB needed)
python scripts/validate_phacomp.py
python scripts/example_usage.py
```

For the full stack including DB and UI, use the Docker recipe below.

---

## Full stack with Docker Compose

This is the recommended way to run AlloyForge — both for your local dev and for VPS deployment.

### Step 1 — configure environment

```bash
cd alloyforge
cp .env.example .env
nano .env   # fill in DEEPSEEK_API_KEY and change passwords
```

Important settings to change in `.env`:
- `DB_PASSWORD` — set a strong password
- `DEEPSEEK_API_KEY` — your DeepSeek key (without it, RAG/LLM endpoints return placeholder messages)
- `UI_SECRET` — random string for session encryption

### Step 2 — copy your processed markdown books

Take the directories MinerU produced in your Google Drive `pdf_output/`, copy them to `data/markdown/`. Expected structure:

```
data/markdown/
  reed_rc_the_superalloys_fundamentals_and_applications/
    auto/
      reed_rc_the_superalloys_fundamentals_and_applications.md
      reed_rc_the_superalloys_fundamentals_and_applications_content_list.json
      images/...
  khimushin_ff_zharoprochnye_stali_i_splavy/
    auto/...
  sims_ch_khagel_v_zharoprochnye_splavy/
    auto/...
  kishkin_st_stroganov_gb_logunov_av_liteinye_zharoprochnye_sp/
    auto/...
  aliofkhazraei_m_superalloys/
    auto/...
  ASM_HandBook_Volume_03_Alloy_Phase_Diagrams/
    auto/...
```

The `BOOK_METADATA` dict in `backend/scripts/ingest_rag.py` maps directory names to titles and authors. If your folder names differ, edit that dict.

### Step 3 — build and start

```bash
cd docker
docker compose up -d --build
```

First build takes 5-10 minutes (downloads PyTorch CPU wheel, NiceGUI, etc.).
Postgres should come up healthy in ~10 seconds, then backend starts and runs Alembic migrations automatically.

Check that all services are healthy:

```bash
docker compose ps
docker compose logs backend | tail -30
```

You should see:
```
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_initial
INFO:     Started server process [...]
INFO:     Uvicorn running on http://0.0.0.0:8000
```

### Step 4 — seed the database

```bash
docker exec -it alloyforge_backend python -m scripts.seed_db
```

This loads:
- 30 elements with PHACOMP parameters (Md, Bo, Nv) and snapshot prices
- 40 reference alloys (CMSX-4, ЖС6У, IN718, MAR-M247, ASM Vol 3 alloys, etc.) with pre-computed PHACOMP

### Step 5 — ingest the RAG knowledge base

```bash
docker exec -it alloyforge_backend python -m scripts.ingest_rag
```

This will:
- Chunk each markdown file (~800 chars/chunk with 100 char overlap)
- Compute bge-m3 embeddings on CPU (~2-5 minutes per book)
- Insert into pgvector with IVFFlat index

Expected for 6 books: ~20-40 minutes, ~3000-8000 chunks.

⚠ The first run will download the bge-m3 model (~2GB). It's cached in a Docker volume for next runs.

### Step 6 — open the UI

Browse to **http://localhost:8080**

You'll see 5 pages in the left sidebar:
- 🧪 **Composition checker** — live PHACOMP as you adjust composition
- 📊 **Bo-Md diagram** — interactive scatter plot of all 40 alloys
- 📚 **Alloy database** — searchable table with filters and detail views
- 🎯 **Design recommender** — input requirements → ranked candidates with LLM trade-off analysis
- 💬 **Knowledge chat** — RAG Q&A over your books

API docs at http://localhost:8000/docs.

---

## Verifying the system works

After setup, test endpoints:

```bash
# Health
curl http://localhost:8000/health

# Stats
curl http://localhost:8000/api/stats

# PHACOMP for CMSX-4
curl -X POST http://localhost:8000/api/phacomp/check \
  -H "Content-Type: application/json" \
  -d '{"composition_wt": {"Cr":6.5,"Co":9,"Mo":0.6,"W":6,"Re":3,"Ta":6.5,"Al":5.6,"Ti":1,"Hf":0.1}, "base":"Ni"}'

# RAG query (requires ingestion done and DEEPSEEK_API_KEY set)
curl -X POST http://localhost:8000/api/rag/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Why is Re added to nickel superalloys?"}'
```

---

## Deploying to your Hostinger VPS

The same `docker-compose.yml` works on the VPS. Steps:

1. Push your `alloyforge` repo to GitHub
2. SSH into VPS, install Docker if not present
3. Clone and configure:

```bash
git clone https://github.com/YOUR_USER/alloyforge.git
cd alloyforge
cp .env.example .env
nano .env       # set strong passwords, DEEPSEEK_API_KEY, etc.

# Copy your markdown directory (from local machine)
# scp -r data/markdown/ vps:~/alloyforge/data/

cd docker
docker compose up -d --build

docker exec alloyforge_backend python -m scripts.seed_db
docker exec alloyforge_backend python -m scripts.ingest_rag
```

4. Reverse proxy with nginx (optional, for HTTPS):

```nginx
server {
    listen 443 ssl;
    server_name alloyforge.yourdomain.com;
    # ... ssl config ...

    location / {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

⚠ With 16 GB RAM on Hostinger VPS, the constraint is bge-m3 (~2.5 GB resident) + PostgreSQL + Python runtimes. Should fit comfortably with ~8-10 GB headroom for typical use.

---

## Project layout

```
alloyforge/
├── README.md                 # this file
├── README_PHACOMP.md         # PHACOMP-specific notes
├── .env.example              # environment template
├── .gitignore
├── backend/                  # FastAPI backend
│   ├── alembic/              # DB migrations
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py           # FastAPI app + endpoints
│   │   ├── api/schemas.py    # Pydantic models
│   │   ├── core/config.py    # Settings (reads .env)
│   │   ├── db/               # SQLAlchemy + sessions
│   │   ├── phacomp/          # PHACOMP calculator (validated)
│   │   ├── services/         # Recommender + element bridge
│   │   ├── cost/             # Cost calculator
│   │   └── rag/              # Embeddings, LLM, RAG service
│   └── scripts/
│       ├── seed_db.py        # Load elements + alloys CSVs
│       └── ingest_rag.py     # Chunk + embed markdown files
├── ui/                       # NiceGUI frontend
│   ├── main.py
│   ├── requirements.txt
│   └── ui_pages/             # 5 pages
├── data/
│   ├── elements/elements_phacomp.csv
│   ├── seeds/reference_alloys.csv
│   └── markdown/             # Place MinerU output here
├── docker/
│   ├── Dockerfile.backend
│   ├── Dockerfile.ui
│   └── docker-compose.yml
└── scripts/                  # Standalone helpers
    ├── validate_phacomp.py
    └── example_usage.py
```

---

## Maintenance commands

**Re-build after code changes:**
```bash
cd docker
docker compose up -d --build backend ui
```

**View logs:**
```bash
docker compose logs -f backend       # follow backend
docker compose logs -f ui
docker compose logs postgres
```

**Reset the database (⚠ destroys all data):**
```bash
docker compose down -v
docker compose up -d
docker exec alloyforge_backend python -m scripts.seed_db
docker exec alloyforge_backend python -m scripts.ingest_rag
```

**Add/update element price (admin):**
```bash
curl -X POST http://localhost:8000/api/elements/price \
  -H "Content-Type: application/json" \
  -d '{"symbol": "Re", "price_usd_kg": 2100, "source": "LME 2026-04"}'
```

**Add a new book to the RAG:**
1. Drop the MinerU `<book_stem>/auto/<book_stem>.md` into `data/markdown/`
2. Add an entry to `BOOK_METADATA` dict in `backend/scripts/ingest_rag.py` (title/author/year)
3. Re-run `docker exec alloyforge_backend python -m scripts.ingest_rag` (skips already-indexed books)

---

## Known limitations (MVP)

1. **PHACOMP estimates Md/Bo via simple partitioning** — values are systematically ~0.05 eV lower than Morinaga published values. Internal thresholds are calibrated to compensate. Relative ranking is preserved. CALPHAD integration (Phase 3, on your home server) will fix this.

2. **No CALPHAD verification stage yet.** The recommender uses pre-computed PHACOMP only. When you're back at your dual-RTX-3090 workstation, integrate `pycalphad` with `mc_ni.tdb` for high-fidelity phase analysis on top candidates.

3. **Co- and Fe-Ni-base alloys use Ni-base parameters as proxy.** Acceptable for MVP screening; refine later.

4. **No authentication.** OK for personal use behind VPN/firewall, NOT for public exposure. Add auth before opening to clients.

5. **Snapshot prices.** Element prices in seed are April 2026 estimates. Update via `POST /api/elements/price` for accurate cost calculations.

6. **Embedding model on CPU.** bge-m3 inference takes ~50ms/query on a typical CPU. Acceptable but noticeable. Switch `EMBEDDING_DEVICE=cuda` if you have a GPU on the deployment host.

---

## What's next (Phase 2 / Phase 3)

- **Phase 2** — when you finish OCR-processing the remaining 4 books, add them via the ingest script. UI doesn't need changes.
- **Phase 3** — on your dual-3090 server:
  - Replace partitioning estimate with CALPHAD γ-composition (using `pycalphad` + `mc_ni.tdb`)
  - Switch `DEEPSEEK_*` → local Ollama with Qwen3-Next-80B
  - Switch `EMBEDDING_DEVICE=cuda`
  - Add multi-objective optimization (NSGA-II / pymoo) for design space exploration
  - Add user auth + multi-user support

For research use only. Not a substitute for experimental validation.
