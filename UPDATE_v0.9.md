# Update to v0.9.0 — Authentication, security hardening, MatCalc TDB option

This is a **major release** that fundamentally changes how AlloyForge is
accessed. Read this entire document before deploying.

## What's new

### 1. Authentication required for all access

Every page now requires login. Accounts are created **only via CLI** —
there is no self-service registration.

The first time you visit the site after upgrading, you'll see a login
page. Without an admin account in the DB, login is impossible — so the
first deployment step is creating yourself as admin.

### 2. Security hardening

Multiple findings from the security audit were fixed:

- **CORS** now reads allowed origins from `ALLOWED_ORIGINS` env (was `*`)
- **API key preview** in `/api/llm-status` now hidden from non-admins
- **Default DB password** removed — `DB_PASSWORD` env is now required
- **All API endpoints** require valid JWT (30-route protection)
- **Dependencies upgraded** to fix 14 known CVEs:
  - NiceGUI 2.7.0 → 2.24.2 (fixes session-sharing CVE-2025-21618 — critical for auth)
  - python-multipart 0.0.12 → 0.0.26+ (fixes 3 CVEs)
  - starlette 0.38.6 → 0.47+ (via FastAPI 0.118+)

### 3. MatCalc TDB integration (optional)

A download script is shipped that fetches MatCalc's free Open Database
Licence TDB files (mc_ni for Ni-base, mc_fe for steels) and validates them
with pycalphad. If they work, you can switch from the shipped
`alloyforge_open_v1.tdb` (8 elements) to a richer one (24+ elements
including Re, Ru, Hf, C, B, Mn, Si, Fe).

**Important**: MatCalc's TDB format may have extensions pycalphad doesn't
support. The script tells you whether it works on YOUR pycalphad version.
If it doesn't load — no problem, the shipped TDB stays as default.

## Database changes

A new migration `0004_users.py` creates the `users` table with columns:
- `id` (PK)
- `email` (unique, indexed)
- `password_hash` (bcrypt, never plain text)
- `full_name`, `role` ('user'/'admin'), `is_active`
- `created_at`, `last_login_at`

Alembic runs this automatically on container start. No data loss.

## Deployment

### Step 1 — generate JWT secret

The backend will refuse to start without a strong `JWT_SECRET`. Generate one:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Add to your VPS `.env`:

```bash
ssh eugen@<your-host>
cd ~/alloyforge/docker
nano .env
```

Add these lines:
```
JWT_SECRET=<paste your generated 32+ char secret here>
JWT_EXPIRY_HOURS=24
ALLOWED_ORIGINS=http://<your-host>:8080
```

If you have HTTPS:
```
ALLOWED_ORIGINS=https://your-domain.com,http://<your-host>:8080
```

### Step 2 — sync code from local

```bash
# On Fedora local:
rsync -avz \
  --exclude '.git' --exclude '__pycache__' --exclude 'venv' \
  --exclude 'node_modules' --exclude '.env' \
  ./ eugen@<your-host>:~/alloyforge/
```

### Step 3 — rebuild containers

```bash
ssh eugen@<your-host>
cd ~/alloyforge/docker
docker compose down
docker compose up -d --build
```

Wait for build (~3-5 min for code changes; longer if first time).
Migration 0004_users runs automatically.

### Step 4 — create your admin account

**This is mandatory** — without an admin user, you can't log in.

```bash
docker exec alloyforge_backend python -m scripts.create_user \
  --email admin@example.com \
  --password 'YourStrongPassword123' \
  --role admin \
  --full-name 'Admin'
```

Replace email and password with your actual values. Password must be
at least 8 characters; bcrypt hashes are stored.

To list users:
```bash
docker exec alloyforge_backend python -m scripts.create_user --list
```

To create additional users:
```bash
docker exec alloyforge_backend python -m scripts.create_user \
  --email user@example.com --password 'SomePass456'
```

To reset a forgotten password:
```bash
docker exec alloyforge_backend python -m scripts.create_user \
  --email user@example.com --password 'NewPass' --reset
```

### Step 5 — log in

Open `http://<your-host>:8080`. You'll see the login page.
Enter your email + password. After login you'll be redirected to the
Composition Checker.

### Step 6 (optional) — try MatCalc TDB

To attempt downloading and validating MatCalc's richer TDB files:

```bash
docker exec alloyforge_backend python -m scripts.download_matcalc_tdb
```

Possible outcomes:

**Best case**: both files download, both work with pycalphad.
You'll see something like:
```
✓ mc_ni: ready to use as TDB
  Set in .env:  ALLOYFORGE_TDB_PATH=/app/data/tdb/mc_ni_v2.033.tdb
```

In that case, add the env var to `.env` and restart backend:
```bash
echo "ALLOYFORGE_TDB_PATH=/app/data/tdb/mc_ni_v2.033.tdb" >> .env
docker compose restart backend
```

The CALPHAD page will now support more elements (Re, Ru, Hf, C, B, Mn, Si, Fe).

**Likely case**: download works but pycalphad fails to load due to
MatCalc format extensions. The script reports the error. No action
needed — the shipped TDB stays default.

**Worst case**: download fails (matcalc.at down or blocked).
Run again later. No action needed.

### Step 7 — verify

```bash
# Check version
curl http://<your-host>:8000/health
# Expected: {"status":"ok","app":"AlloyForge","version":"0.9.0"}

# Check that endpoints are now protected
curl http://<your-host>:8000/api/alloys
# Expected: {"detail":"Authentication required"}

# Login
curl -X POST http://<your-host>:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"YourStrongPassword123"}'
# Expected: {"access_token":"eyJ...","user":{...}}

# Use the token
TOKEN=<paste access_token>
curl -H "Authorization: Bearer $TOKEN" http://<your-host>:8000/api/alloys?limit=5
# Expected: array of 5 alloys
```

## Troubleshooting

### Backend won't start

Check logs:
```bash
docker compose logs backend --tail 50
```

Common issues:
- `JWT_SECRET environment variable must be set` — add it to `.env`
- `password authentication failed` — `DB_PASSWORD` not set in `.env`
- Migration error — run `docker exec alloyforge_backend alembic current`
  to see current revision; should be `0004_users` after upgrade

### Can't log in

```bash
# Verify your user exists
docker exec alloyforge_backend python -m scripts.create_user --list

# If not listed, create it
docker exec alloyforge_backend python -m scripts.create_user \
  --email YOUR@EMAIL --password 'PASS' --role admin

# If listed but login fails, reset password
docker exec alloyforge_backend python -m scripts.create_user \
  --email YOUR@EMAIL --password 'NewPass' --reset
```

### Browser keeps showing login page after successful login

Clear browser cookies and try again. The auth token is stored in an
HttpOnly cookie + browser session. NiceGUI uses storage_secret from env.
If you've changed `UI_SECRET` env, all sessions are invalidated.

### "Cannot reach backend" errors in UI

The UI passes the auth token automatically via the `_http.authed_client`
helper. If a request comes back 401, the issue is usually expired token —
log out and back in.

### How to revert to v0.8.2

Auth migration is reversible. To roll back:

```bash
docker exec alloyforge_backend alembic downgrade 0003_property_estimates
# Then restore v0.8.2 code from previous archive
```

## What changed under the hood

For developers / curious users, the key code changes:

- New: `backend/app/auth/core.py` — bcrypt + JWT + FastAPI dependencies
- New: `backend/scripts/create_user.py` — user CLI
- New: `backend/scripts/download_matcalc_tdb.py` — TDB downloader
- New: `backend/alembic/versions/0004_users.py` — users migration
- New: `ui/ui_pages/login_page.py` — login page
- New: `ui/ui_pages/_http.py` — auth-aware HTTP client helper
- Modified: `backend/app/main.py` — auth middleware on /api/*
- Modified: `backend/app/core/config.py` — no default DB password
- Modified: All UI pages — use `authed_client` instead of raw httpx
- Modified: `backend/requirements.txt` — bcrypt, PyJWT, slowapi added;
  fastapi/python-multipart upgraded for CVE fixes
- Modified: `ui/requirements.txt` — nicegui >= 2.24.2 (fixes CVE-2025-21618)

## Security audit summary

The full audit is in `SECURITY_AUDIT.md` in the repo. Key findings,
status as of v0.9:

| Finding | Severity | Status |
|---|---|---|
| CORS allow_origins=* | High | ✅ Fixed |
| /admin/backfill no auth | High | ✅ Fixed by global auth |
| DELETE /alloys/{id} no auth | High | ✅ Fixed by global auth |
| /elements/price no auth | Medium | ✅ Fixed |
| API key preview leak | Medium | ✅ Fixed (admin-only now) |
| Default DB password | Medium | ✅ Fixed |
| No throttling on CALPHAD | Medium | ⏳ slowapi installed, not yet wired |
| No audit log | Low | ⏳ deferred to v0.10 |
| transformers RCE CVE | High | ⏳ requires major version bump, deferred |

The remaining items are not exploitable without authentication, which
is now required for all access.
