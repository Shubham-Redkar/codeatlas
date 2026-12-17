# CodeAtlas — Deployment Readiness Assessment

This document summarizes CodeAtlas MVP deployment readiness, infrastructure requirements, security boundaries, and the `backend/uv.lock` reproducibility assessment.

## 1. Application & Build Readiness
- **Backend (FastAPI + Python 3.13):** Ready for containerization (`uvicorn app.main:app` or `gunicorn -k uvicorn.workers.UvicornWorker`). Requires `git` binary installed in the container image for repository cloning.
- **Frontend (Next.js 16):** `npm run build` produces a verified production bundle. In production, configure `/api/backend/*` reverse-proxy routing or `NEXT_PUBLIC_API_BASE_URL` so auth cookies share the same origin or proper `SameSite` policy.
- **Database (PostgreSQL 16+ / 19 + `pgvector` 1.0.0):** Alembic head `e5f6a7b8c9d0` manages schema, `vector(1024)` columns, and HNSW cosine index `idx_code_chunks_embedding_hnsw`.

## 2. Environment Variables & Secret Management
Required production configuration (never commit `.env` files):
- `ENVIRONMENT=production`
- `DATABASE_URL` (PostgreSQL `asyncpg` DSN with least-privilege role)
- `JWT_SECRET_KEY` (high-entropy 32+ byte secret; never use the dev fallback)
- `FRONTEND_ORIGIN` (exact HTTPS origin for CORS & OAuth redirects)
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`
- `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL=qwen3-embedding:0.6b`, `OLLAMA_LLM_MODEL=qwen2.5-coder:7b`

## 3. HTTPS, Cookies, CORS & Rate Limiting
- **Cookies:** Ensure HTTPS termination so refresh cookies, OAuth state cookies, and reauth handoff cookies are transmitted over TLS (`Secure` flag enforced outside localhost/dev).
- **CORS:** Restricted to `FRONTEND_ORIGIN` with `allow_credentials=True`.
- **Reverse-Proxy Rate Limiting:** Apply edge/proxy rate limiting (e.g., Nginx/Caddy/Cloudflare) on `/api/v1/auth/*`, `/api/v1/repositories` (ingestion), and `/api/v1/repositories/*/query` in addition to the backend's in-memory password-attempt throttling.

## 4. Operational Requirements
- **Security-Token Cleanup:** Schedule periodic execution of `purge_expired_security_tokens` (or SQL `DELETE FROM consumed_security_tokens WHERE expires_at < now()`) so the replay table stays bounded.
- **Backup Restoration:** Maintain automated `pg_dump -F c` backups (compatible with PostgreSQL 19 + `pgvector`) and test restoration into a scratch database.
- **Temporary Clone Storage:** Ingestion clones into temporary directories cleaned up after indexing; ensure `/tmp` has sufficient ephemeral disk space and `git` timeouts (`300s` clone timeout) match reverse-proxy timeouts.
- **Request Timeouts:** Configure reverse-proxy read timeouts to at least `120s` for `/api/v1/repositories` and `/api/v1/repositories/*/query` while Ollama inference runs synchronously.

## 5. Production Ollama Hosting Considerations
A deployed backend **cannot** assume `localhost:11434` hosts `qwen3-embedding:0.6b` and `qwen2.5-coder:7b`. Before deployment (Task 4T), choose one of:
1. **Dedicated Ollama GPU/CPU VM or Container:** Run Ollama on a private network host with both models pre-pulled, and point `OLLAMA_BASE_URL` to that private endpoint.
2. **Hosted Inference API (Future Adapter):** Replace or wrap `app/retrieval/embedding.py` and `app/llm/client.py` for a managed API while **preserving `1024`-dimensional vector compatibility** (or re-embedding if the model changes).

## 6. Dependency Management (`backend/uv.lock`)
- `Makefile` and `README.md` standardize on `uv` (`uv sync`, `uv run`).
- `backend/uv.lock` is tracked in Git and currently has uncommitted lockfile updates (59 insertions, 2 deletions) from `pyproject.toml` dependency additions. Committing an up-to-date `uv.lock` is recommended for reproducible container builds (`uv sync --frozen`).

## 7. Zero-Cost Production Container & Resource Safeguards (Task 4T.2B)
- **Container Image (`backend/Dockerfile`):** Multi-stage `python:3.13-slim` + `uv:0.6` (`uv sync --frozen --no-dev --no-install-project`), non-root `codeatlas` user, single Uvicorn worker (`--workers 1`), verified at `72.38 MiB` RSS under a `512 MiB` / `0.5 CPU` Docker memory limit.
- **Database Pool Sizing:** `db_pool_size=3`, `db_max_overflow=2`, `db_pool_timeout_seconds=10.0`, `db_pool_recycle_seconds=300`, `db_connect_timeout_seconds=10.0` for Neon Free + single-worker Render Free.
- **Repository & Memory Bounds:** `max_repositories_per_user=3`, `max_repository_files=100`, `max_repository_chunks=100`, `max_repository_embedding_tokens=20000`, `max_repository_file_bytes=262144`, `max_repository_total_bytes=2097152`, `max_clone_disk_bytes=52428800`, `git_clone_timeout_seconds=45`, `max_request_body_bytes=1048576`, and `argon2_max_concurrency=2`.
- **CORS & Health Readiness:** `localhost:3000` / `127.0.0.1:3000` origins are excluded when `ENVIRONMENT=production`. `/health/ready` verifies both database connectivity and active settings validation.
- **Backup Restoration Note:** On local PostgreSQL where the `codeatlas` role is non-superuser, `CREATE EXTENSION IF NOT EXISTS vector` in a brand-new database requires a superuser role; on Neon Free, `CREATE EXTENSION vector` is supported by Neon's managed database owner role.

## 8. Development Migration & Deployment Acceptance (Task 4T.2B.1)
- **Backup & Restoration Drill:** Created `~/.codeatlas_backups/codeatlas_pre_4t2b1_20261217_210053.dump` (`596,098` bytes, `64` entries, SHA-256 `686f40568c6edd06a85dcc5e72237a639e26f241a77b430165dfc7a8a9df82c6`, `0600` permissions). Restored cleanly (`pg_restore` exit `0`) into `codeatlas_restore_test` with `pgvector 1.0.0`, `vector(1024)`, valid HNSW index, `27` checked constraints, and matching table counts (`5` repos, `652` files, `2216` chunks, `2360` symbols, `2356` relationships, `1108` dependencies, `2` users, `2` identities, `43` refresh tokens).
- **Development Migration (`f6a7b8c9d0e1`):** Applied `alembic upgrade head` on `codeatlas`; `usage_quota_counters` created with `uq_usage_quota_counter_bucket`, 4 check constraints, and `ix_usage_quota_counters_window_start`; all existing development data preserved.
- **Production-Defaults Acceptance:** Verified `pytest-dev/iniconfig` (`18` files, `86` chunks) end-to-end under strict production limits (`100` files, `100` chunks, `20,000` tokens) with mocked Gemini/Groq (`embedding_status=completed`, `gemini:gemini-embedding-001:dim=1024`, Code Explorer, Dependency Graph, hybrid reasoning + citation validation), `413` rejection of `keleshev/schema`, and `429` + `Retry-After` on daily import quota exhaustion.
- **Constrained Container Acceptance (`512 MiB` / `0.5 CPU`):** Verified `iniconfig` ingestion (`201`), 4-way concurrent reasoning burst (`[200, 200, 429, 429]`), zero leaked concurrency slots (`200` post-burst), `OOMKilled=false`, kernel cgroup peak memory **`230.91 MiB`**, `0` orphan `/tmp` dirs, and `0` orphan `git` processes.
- **Remaining Cloud-Specific Verification:** Neon Free DB provisioning (Task 4T.3), Render Free backend deployment, Vercel Hobby frontend deployment, and production Google/GitHub OAuth redirect verification.

## 9. Neon Production Database Setup and Migration (Task 4T.3)
- **Provisioned Database:** Neon Free (AWS Asia Pacific, Singapore), PostgreSQL `18.7`, `pgvector 0.8.7`, database `codeatlas`, non-superuser role `codeatlas_owner`, direct endpoint `ep-cold-dust-biurglxt.c-5.ap-southeast-1.aws.neon.tech:5432`.
- **Verified `asyncpg` TLS (`backend/app/database/url.py`):** `prepare_asyncpg_connection` converts `postgresql://` / `postgres://` to `postgresql+asyncpg://`, preserves URL-encoded credentials, strips libpq-only query parameters (`sslmode`, `channel_binding`), and attaches `ssl.SSLContext` (`CERT_REQUIRED`, `check_hostname=True`, TLS 1.2+) for production and remote hosts.
- **Direct vs. Pooled Strategy:** The direct Neon endpoint is used for Alembic migrations and is sufficient for the initial single-worker Render Free backend (`--workers 1`, `db_pool_size=3`, `db_max_overflow=2`, `db_pool_timeout_seconds=10.0`, `db_pool_recycle_seconds=300`, `db_connect_timeout_seconds=10.0`), avoiding PgBouncer prepared-statement complexity.
- **Migration & Verification Procedure:** Validate exact target hostname, database name, role, non-superuser status, and empty `public` schema before running `alembic upgrade head` (`f6a7b8c9d0e1`). Verify all 11 application tables, `vector(1024)` column, valid HNSW `vector_cosine_ops` index, zero seeded rows, and `check_database()` readiness.
- **Credential Handling & Free-Tier Notes:** Never store Neon credentials in Git or overwrite local `backend/.env`. Neon Free scales compute to zero after inactivity, so initial cold-start connections may incur brief wake-up latency (bounded by `db_connect_timeout_seconds`).
