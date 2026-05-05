# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

**AlloyForge** — research assistant for designing heat-resistant Ni/Co/Fe-based superalloys. Current version: **0.9.0** (auth, security hardening, CALPHAD analysis, MatCalc TDB option).

Three components, one stack:

- **backend** — FastAPI + SQLAlchemy(async) + Alembic. JWT-protected endpoints for PHACOMP, alloy DB, cost, recommendation, CALPHAD analysis, property estimation, RAG. Bcrypt + PyJWT for auth.
- **ui** — NiceGUI app: login + composition checker, Bo-Md diagram, alloy DB browser, design recommender, CALPHAD analysis, RAG chat, help. All pages auth-gated.
- **data store** — PostgreSQL 16 + `pgvector` for relational data and 1024-dim `bge-m3` embeddings.

External services: DeepSeek API (LLM for RAG/trade-off analysis), HuggingFace (`BAAI/bge-m3`, CPU by default), pycalphad (uses shipped `data/tdb/alloyforge_open_v1.tdb`; optional MatCalc TDB via `scripts.download_matcalc_tdb`).

## Layout

```
backend/
  app/
    main.py                # FastAPI entrypoint; auth middleware on /api/*; CORS via ALLOWED_ORIGINS
    api/schemas.py         # Pydantic request/response models
    core/config.py         # pydantic-settings; reads .env (no default DB password)
    db/                    # SQLAlchemy ORM + async session; Element/Alloy/Book/Chunk/User/...
    auth/core.py           # bcrypt + PyJWT + FastAPI deps for current_user/admin
    phacomp/               # Md/Bo/Nv calculator + γ partitioning (validated)
    calphad/               # pycalphad service + microstructure analysis
    properties/estimator.py# property estimation pipeline (creep, density, ...)
    services/              # recommender, elements bridge, melt_practice, technology_advisor
    cost/                  # cost calculator
    rag/                   # bge-m3 embeddings + DeepSeek LLM + RAG service
  alembic/versions/        # 0001 initial · 0002 custom alloys · 0003 property estimates · 0004 users
  scripts/
    seed_db.py             # loads elements + reference alloys CSVs
    ingest_rag.py          # chunks + embeds markdown sources
    ingest_materials.py    # bulk-import alloys from a structured source
    backfill_estimates.py  # populate property estimates for existing alloys
    cleanup_duplicates.py  # de-dupe alloys
    create_user.py         # CLI-only user mgmt (admin/user, --reset, --list, --deactivate)
    download_matcalc_tdb.py# fetch + validate MatCalc Open TDBs for richer CALPHAD
ui/
  main.py                  # NiceGUI app, layout + routing; auth-gated pages
  ui_pages/
    login_page.py          # email + password → JWT cookie
    _http.py               # authed httpx client used by every page
    composition_checker.py  bo_md_diagram.py  alloy_database.py
    design_recommender.py   calphad_analysis.py  rag_chat.py  help_page.py
data/
  elements/elements_phacomp.csv  # 30 elements w/ PHACOMP params
  seeds/reference_alloys.csv     # reference alloys (CMSX-4, ЖС6У, IN718, ...)
  tdb/alloyforge_open_v1.tdb     # shipped CALPHAD database (8 elements)
  markdown/                      # gitignored — drop OCR'd metallurgy sources here
docker/
  docker-compose.yml             # postgres + backend + ui (env_file ../.env)
  Dockerfile.backend  Dockerfile.ui
  fix_db_password.sh             # helper to reset Postgres password in pgdata volume
scripts/                         # standalone helpers (no DB needed)
  validate_phacomp.py  example_usage.py
```

## Common commands

```bash
# Local dev (PHACOMP only, no DB)
python3 -m venv venv && source venv/bin/activate
pip install -r backend/requirements.txt
python scripts/validate_phacomp.py

# Full stack — first ensure .env has DB_PASSWORD, JWT_SECRET (≥16 chars),
# ALLOWED_ORIGINS, DEEPSEEK_API_KEY, UI_SECRET, PUBLIC_BACKEND_URL.
cd docker && docker compose up -d --build
docker exec -it alloyforge_backend python -m scripts.seed_db
docker exec -it alloyforge_backend python -m scripts.ingest_rag
# v0.9: every page is auth-gated — create at least one admin before logging in
docker exec -it alloyforge_backend python -m scripts.create_user \
  --email admin@example.com --password '<strong>' --role admin
# Optional: try richer CALPHAD database
docker exec -it alloyforge_backend python -m scripts.download_matcalc_tdb

# Logs / reset
docker compose logs -f backend
docker compose down -v   # destroys data
```

UI: http://localhost:8080 · API docs: http://localhost:8000/docs (most routes require `Authorization: Bearer <token>`).

## Conventions / gotchas

- **Async SQLAlchemy everywhere.** Routes take `session: AsyncSession = Depends(get_session_dep)`. Don't mix in sync sessions.
- **Settings come from `app.core.config.settings`** which reads `.env`. Never hardcode DB URLs, model names, or API keys. JWT/auth env (`JWT_SECRET`, `JWT_EXPIRY_HOURS`) are read directly via `os.environ` in `app/auth/core.py`, not via the Settings class — keep that split intentional.
- **Backend refuses to start without `JWT_SECRET` (≥16 chars) when `DEBUG=false`.** With `DEBUG=true` it logs a warning and uses an insecure default. Don't ship `DEBUG=true` to production.
- **CORS is driven by `ALLOWED_ORIGINS`** (comma-separated). No wildcard fallback — a missing env means an empty list and no origin is allowed.
- **No self-service registration.** Users are created exclusively via `scripts.create_user` (CLI). Roles: `user` / `admin`. Passwords are bcrypt-hashed.
- **PHACOMP outputs are systematically ~0.05 eV below Morinaga published values** because γ-matrix is estimated via partitioning, not CALPHAD. Thresholds in `phacomp/calculator.py` are calibrated to compensate. Do not "fix" this by shifting absolute values — relative ranking is what's preserved.
- **Co- and Fe-Ni-base alloys reuse Ni-base parameters as a proxy.** Acceptable for MVP screening; flagged in `confidence`.
- **CALPHAD layer:** the shipped TDB (`data/tdb/alloyforge_open_v1.tdb`) covers 8 elements. To use a richer one, run `scripts.download_matcalc_tdb`; if pycalphad accepts the file, set `ALLOYFORGE_TDB_PATH` in `.env` and restart the backend. MatCalc TDB extensions sometimes fail to parse — that's expected, fall back to the shipped TDB.
- **`data/markdown/` is gitignored.** RAG ingestion expects `data/markdown/<source_stem>/auto/<source_stem>.md`. The directory → title/author map lives in `BOOK_METADATA` inside `backend/scripts/ingest_rag.py`.
- **bge-m3 is CPU by default** (~50 ms/query). Set `EMBEDDING_DEVICE=cuda` only if the deployment host has an NVIDIA GPU.
- **Known RAG ingestion issue:** sentence-transformers may trip `torch.load`'s security check on torch <2.6 and refuse to load bge-m3 (CVE-2025-32434). v0.9's `requirements.txt` should pin a working pair — if ingestion fails with that error, bump torch.
- **slowapi is installed but not yet wired** for rate-limiting CALPHAD endpoints (deferred per `SECURITY_AUDIT.md`).

## Roadmap signals

- ✅ Done in v0.9: auth, CORS hardening, CALPHAD pipeline (basic), property estimates, custom alloys, MatCalc TDB option.
- ⏳ Deferred / open: rate-limit CALPHAD via slowapi · audit log (planned for v0.10) · `transformers` major-version bump for the open RCE CVE.
- Phase 3 (CUDA-capable host) — swap DeepSeek for a local LLM (e.g. via Ollama); set `EMBEDDING_DEVICE=cuda`; add multi-objective optimization (NSGA-II / pymoo) for design-space exploration.

---

# Changelog

All notable changes to this repository, newest first. Update this section whenever code, config, or data changes.

Format: `## YYYY-MM-DD — short title` followed by bullets describing what changed and why. Reference commit hashes when available.

## 2026-05-05 — v0.9.0 imported (commit `3bf19cc`)

- Replaced project tree with the contents of `alloyforge_v0.9.tar.gz` while preserving `CLAUDE.md`, `LICENSE`, and the previously-applied README badges + de-personalisation.
- New backend modules: `app/auth/` (bcrypt + JWT), `app/calphad/{service,microstructure}.py`, `app/properties/estimator.py`, `app/services/{melt_practice,technology_advisor}.py`.
- New scripts: `create_user.py`, `download_matcalc_tdb.py`, `ingest_materials.py`, `backfill_estimates.py`, `cleanup_duplicates.py`.
- New UI pages: `login_page.py`, `calphad_analysis.py`, `help_page.py`; shared `_http.py` for authed httpx.
- New migrations: `0002_custom_alloys`, `0003_property_estimates`, `0004_users`.
- New data: `data/tdb/alloyforge_open_v1.tdb` (shipped CALPHAD database).
- New docs: `UPDATE_v0.9.md`, `DEMO_GUIDE.md`, `THEORY.md`, `SECURITY_AUDIT.md`.
- Personal references scrubbed across the new docs/scripts: VPS IP `72.62.2.144` → `<your-host>`, `eugen@example.com` → `admin@example.com`, project-author name removed from CLI examples, GPU-model mentions removed.
- README status badge bumped to **v0.9.0**, page list updated to mention auth + CALPHAD analysis page.
- Patched `.env.example`: added `JWT_SECRET`, `JWT_EXPIRY_HOURS`, `ALLOWED_ORIGINS` (v0.9 requires them but the original archive forgot to document them).
- Stack not yet started — user is rebuilding Docker containers manually.

## 2026-05-05 — README cleanup + badges

- Added badges to `README.md`: license (AGPL-3.0), status (MVP v0.1.0), Python versions, stack, last commit.
- Removed personal/specific references from `README.md`: dropped book count and the named book list, dropped Hostinger VPS / dual-RTX-3090 / "your home server" mentions. RAG section now describes loading any metallurgy literature OCR'd to markdown; deployment section is generic VPS.

## 2026-05-05 — CLAUDE.md added, AGPL-3.0 license, repo published to GitHub

- Added `CLAUDE.md` (this file) with project orientation, conventions, and a changelog section for tracking future changes.
- Added `LICENSE` (GNU AGPL-3.0) — chosen for strong copyleft + network-use clause, leaving room for dual-licensing to commercial clients later.
- Removed stray `Info.txt` (a paste of an old `ingest_rag` error log; not part of the project).
- Pushed the repository to `https://github.com/eugenmik/alloyforge` (initial publication of the MVP code, public).

## 2026-04-26 — UI pages landed (commit `7af887e`)

- Added 5 NiceGUI pages: alloy database browser, Bo-Md diagram, composition checker, design recommender, and RAG chat (`ui/ui_pages/`).
- Wired pages through `ui/main.py` with sidebar navigation.

## Pre-history (before 2026-04-26)

- Initial scaffolding: FastAPI backend (`backend/app/`), Alembic migrations, async SQLAlchemy models for elements/alloys/books/chunks/history.
- PHACOMP computational core (`backend/app/phacomp/`) — 30-element database with Md/Bo/Nv parameters, γ-matrix partitioning, calculator validated against ~10 published Md_γ values (mean abs deviation 0.05 eV).
- 40 reference alloys seeded from `data/seeds/reference_alloys.csv` (CMSX-4, ЖС6У, IN718, MAR-M247, ASM Vol 3 entries, etc.).
- RAG pipeline: bge-m3 embeddings + pgvector + DeepSeek LLM, with chunk/ingest script.
- Cost calculator and design recommender services.
- Docker Compose stack (postgres + backend + ui), Dockerfiles, `.env.example`.
- Standalone scripts: `validate_phacomp.py`, `example_usage.py`, plus `README.md` and `README_PHACOMP.md`.
