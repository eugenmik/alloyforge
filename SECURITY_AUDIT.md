# AlloyForge Security Audit Report (v0.8.2)

Performed: 2026-04-28
Reviewer: AI security review of source code + automated dependency audit

## Executive summary

**3 HIGH severity issues, 4 MEDIUM, 2 LOW** in application code.
**6 CVEs** in backend dependencies, **9 CVEs** in UI dependencies.

The application has **no current authentication**, meaning all endpoints
including `/api/admin/backfill-estimates` (DoS vector), `DELETE /api/alloys/{id}`
(data loss), and `/api/elements/price` (data integrity) are accessible
without credentials. This is the dominant risk and is being addressed in v0.10.

## Application code findings

### HIGH-1: CORS misconfiguration

**File:** `backend/app/main.py:64`
**Issue:** `allow_origins=["*"]` permits any origin. With credentials enabled
this would be a serious risk; without credentials it allows any third-party
site to read API responses on behalf of users (CSRF-style data exfiltration).

**Fix:** Read from environment variable, default to localhost only.

```python
allowed_origins = os.environ.get("ALLOWED_ORIGINS", "http://localhost:8080").split(",")
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, ...)
```

### HIGH-2: Admin endpoint without authentication

**File:** `backend/app/main.py` — `/api/admin/backfill-estimates`
**Issue:** Anonymous users can trigger a 30-60 second CPU-intensive operation.
Repeated calls cause complete service unavailability.

**Fix:** Require authentication for `/admin/*` endpoints (v0.10).
**Mitigation now:** Add per-IP rate limit + concurrency check.

### HIGH-3: Destructive endpoints without authentication

**Files:** `backend/app/main.py`
- `DELETE /api/alloys/{id}` — anyone can delete custom alloys
- `POST /api/elements/price` — anyone can change element prices in DB

**Fix:** Require authentication (v0.10).

### MEDIUM-1: API key preview leakage

**File:** `backend/app/main.py:84` — `/api/llm-status`
**Issue:** Returns `key_preview = "sk-40f...fe79"` to anyone. Provides
information to attackers about which provider is used and ~10 chars
of the key.

**Fix:** Return only `key_configured: bool`. Move detailed diagnostics
behind admin auth.

### MEDIUM-2: Default DB password in code

**File:** `backend/app/core/config.py:32`
**Issue:** `db_password: str = "alloyforge"` — if deployed without `.env`,
DB will use this trivially-guessable password.

**Fix:** Default to empty string, fail loudly at startup if not configured
in production mode.

### MEDIUM-3: No throttling on CALPHAD endpoints

**File:** `backend/app/main.py` — `/api/calphad/*`
**Issue:** Each phase-diagram or pseudo-binary call uses CPU for 30-60 sec.
A user with curl can trigger many parallel calls and exhaust the thread
pool, blocking all other operations.

**Fix:** Per-IP rate limit + max-concurrent semaphore for CALPHAD.

### MEDIUM-4: Internal exception detail leakage

**Files:** Multiple `raise HTTPException(detail=str(e)[:200])` patterns
**Issue:** Some exceptions may include stack info, file paths, or DB
schema details that help attackers map the system.

**Fix:** In production, return generic messages to users; log details
server-side only.

### LOW-1: No rate limiting anywhere

**Issue:** Only constrained by VPS resource limits.
**Fix:** Add `slowapi` middleware with global default limits + stricter
per-endpoint where appropriate.

### LOW-2: No audit log for sensitive operations

**Issue:** Element price changes, alloy deletions, custom alloy creations
are not logged with attribution.
**Fix:** Add audit log table once auth is in place (records user_id, action, timestamp, target).

## Dependency vulnerabilities (pip-audit)

### Backend (`backend/requirements.txt`)

| Package | Version | CVE | Fix Version | Severity |
|---|---|---|---|---|
| python-multipart | 0.0.12 | CVE-2024-53981 (DoS) | 0.0.18 | Medium |
| python-multipart | 0.0.12 | CVE-2026-24486 (Path traversal) | 0.0.22 | Medium |
| python-multipart | 0.0.12 | CVE-2026-40347 (DoS) | 0.0.26 | Low |
| starlette | 0.38.6 | CVE-2024-47874 (DoS multipart) | 0.40.0 | Medium |
| starlette | 0.38.6 | CVE-2025-54121 (DoS) | 0.47.2 | Low |
| transformers | 4.57.6 | CVE-2026-1839 (RCE via torch.load) | 5.0.0rc3 | High |

**Note on transformers:** Major version bump (4→5). May break
compatibility with sentence-transformers 3.2.1. Test before deploying
or pin sentence-transformers to a version that works with transformers 5.

**Note on multipart/starlette:** All DoS-class issues only matter if the
app accepts `multipart/form-data` — currently only used for the future
file upload feature. Low practical risk now, important to fix before
adding uploads.

### UI (`ui/requirements.txt`)

NiceGUI 2.7.0 has **9 known CVEs**. Most relevant:

| CVE | Issue | Fix | Severity |
|---|---|---|---|
| CVE-2025-21618 | Session sharing across browsers | 2.9.1 | **HIGH** (blocks auth!) |
| CVE-2025-53354 | XSS via ui.html() | 3.0.0 | Medium |
| CVE-2026-25516 | XSS via ui.markdown() | 3.7.0 | Medium |
| CVE-2025-66645 | Path traversal in add_media_files | 3.4.0 | Medium |
| CVE-2026-27156 | XSS via run_method eval() | 3.8.0 | Medium |
| CVE-2026-25732 | Path traversal in upload | 3.7.0 | High |
| CVE-2026-33332 | DoS via media OOM | 3.9.0 | Medium |
| CVE-2025-66469 | XSS via add_css | 3.4.0 | Medium |
| CVE-2025-66470 | XSS via interactive_image | 3.4.0 | Medium |

**Critical action:** Upgrade NiceGUI to ≥2.9.1 immediately to fix
session sharing. This is **mandatory before adding authentication**
because the bug would cause logged-in users to share sessions.

NiceGUI 3.x is a major bump and may require code changes. Need to test.

## Recommendations (prioritized)

### Immediate (v0.9 — security patch)
1. Upgrade NiceGUI to ≥2.9.1 (CVE-2025-21618)
2. Upgrade python-multipart to ≥0.0.26
3. Upgrade starlette to ≥0.47.2
4. Move CORS origins to environment variable
5. Hide API key preview from `/llm-status` (return bool only)
6. Remove default DB password
7. Add basic per-IP rate limiting (slowapi)

### Soon (v0.10 — auth)
1. Add user authentication (email + password, bcrypt, JWT)
2. Protect destructive endpoints (DELETE alloys, price edits, admin)
3. Require login for write operations; read-only for anonymous
4. Audit log for sensitive operations

### Later (v0.11+ — hardening)
1. Upgrade transformers to v5 + test embeddings still work
2. Upgrade NiceGUI to 3.x (major refactor)
3. Add CSP headers
4. HTTPS-only cookies + secure flag
5. Password reset flow
6. Email confirmation
7. 2FA option

## Files audited (no findings)

- All ORM queries use SQLAlchemy parameterized statements (no SQL injection)
- No `eval()`, `exec()`, or `pickle.loads()` on untrusted data
- No secrets logged in code paths
- `ui.html()` calls only use server-controlled or numeric content
- TDB file path is fixed, not user-supplied (no path traversal there)
- Microstructure SVG generated server-side from numeric phase data only
