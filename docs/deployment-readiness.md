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
