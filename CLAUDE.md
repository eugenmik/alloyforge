# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

**AlloyForge** — research assistant for designing heat-resistant Ni/Co/Fe-based superalloys. MVP v0.1.0.

Three components, one stack:

- **backend** — FastAPI + SQLAlchemy(async) + Alembic. Endpoints for PHACOMP, alloy DB, cost, recommendation, RAG.
- **ui** — NiceGUI app, 5 pages (composition checker, Bo-Md diagram, alloy DB browser, design recommender, RAG chat).
- **data store** — PostgreSQL 16 + `pgvector` for relational data and 1024-dim `bge-m3` embeddings.

External services: DeepSeek API (LLM for RAG/trade-off analysis), HuggingFace (`BAAI/bge-m3`, CPU by default).

## Layout

```
backend/
  app/
    main.py            # FastAPI entrypoint, all routes
    api/schemas.py     # Pydantic request/response models
    core/config.py     # Settings (reads .env)
    db/                # SQLAlchemy ORM + async session
    phacomp/           # Computational core: Md/Bo/Nv calculator + γ partitioning
    services/          # recommender + element bridge
    cost/              # cost calculator
    rag/               # embeddings, LLM client, RAG service
    calphad/           # placeholder for Phase 3 (CALPHAD via pycalphad)
    models/  utils/    # placeholders
  alembic/             # migrations (auto-applied at backend startup)
  scripts/seed_db.py   # loads elements + reference alloys CSVs
  scripts/ingest_rag.py# chunks + embeds markdown books
ui/
  main.py              # NiceGUI app, layout + routing
  ui_pages/            # one file per page
data/
  elements/elements_phacomp.csv   # 30 elements w/ PHACOMP params
  seeds/reference_alloys.csv      # 40 commercial alloys
  markdown/                       # MinerU-processed books (gitignored)
docker/
  docker-compose.yml   # postgres + backend + ui
  Dockerfile.backend   Dockerfile.ui
scripts/               # standalone helpers (no DB needed)
  validate_phacomp.py  example_usage.py
```

## Common commands

```bash
# Local dev (PHACOMP only, no DB)
python3 -m venv venv && source venv/bin/activate
pip install -r backend/requirements.txt
python scripts/validate_phacomp.py

# Full stack
cd docker && docker compose up -d --build
docker exec -it alloyforge_backend python -m scripts.seed_db
docker exec -it alloyforge_backend python -m scripts.ingest_rag

# Logs / reset
docker compose logs -f backend
docker compose down -v   # destroys data
```

UI: http://localhost:8080 · API docs: http://localhost:8000/docs

## Conventions / gotchas

- **Async SQLAlchemy everywhere.** Routes take `session: AsyncSession = Depends(get_session_dep)`. Don't mix in sync sessions.
- **Settings come from `app.core.config.settings`** which reads `.env`. Never hardcode DB URLs, model names, or API keys.
- **PHACOMP outputs are systematically ~0.05 eV below Morinaga published values** because γ-matrix is estimated via partitioning, not CALPHAD. Thresholds in `phacomp/calculator.py` are calibrated to compensate. Do not "fix" this by shifting absolute values — relative ranking is what's preserved.
- **Co- and Fe-Ni-base alloys reuse Ni-base parameters as a proxy.** Acceptable for MVP screening; flagged in `confidence`.
- **`data/markdown/` is gitignored.** RAG ingestion expects MinerU output at `data/markdown/<book_stem>/auto/<book_stem>.md`. The book → title/author map lives in `BOOK_METADATA` inside `backend/scripts/ingest_rag.py`.
- **bge-m3 is CPU by default** (~50 ms/query). Set `EMBEDDING_DEVICE=cuda` only if the deployment host has an NVIDIA GPU.
- **Known issue (see `Info.txt`):** sentence-transformers 3.2.1 trips a `torch.load` security check on torch <2.6 and refuses to load bge-m3. Bumping torch (or sentence-transformers) is required before RAG ingestion will succeed.
- **No auth.** OK for personal/VPN use; do not expose publicly without adding it.
- **CORS is wildcard (`*`)** in `backend/app/main.py` — tighten before any public deployment.

## Roadmap signals

- Phase 2 — finish OCR for remaining books, re-run `ingest_rag` (skips already-indexed books).
- Phase 3 (CUDA-capable host) — replace partitioning estimate with `pycalphad` + `mc_ni.tdb`; swap DeepSeek for a local LLM (e.g. via Ollama); enable GPU embeddings (`EMBEDDING_DEVICE=cuda`); add multi-objective optimization (NSGA-II / pymoo); add auth.

---

# Changelog

All notable changes to this repository, newest first. Update this section whenever code, config, or data changes.

Format: `## YYYY-MM-DD — short title` followed by bullets describing what changed and why. Reference commit hashes when available.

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
