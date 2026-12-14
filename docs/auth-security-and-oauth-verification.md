# CodeAtlas Authentication Security Readiness & Live OAuth Checklist

## 1. Production Security Readiness

### Transport, Cookies, and CORS
- **HTTPS Required:** Production deployments (`ENVIRONMENT=production`) must terminate TLS at the reverse proxy/gateway and serve both frontend and backend over HTTPS so `Secure` HttpOnly cookies (`codeatlas_refresh_token`, `codeatlas_oauth_state`, `codeatlas_reauth_oauth_state`, `codeatlas_reauth_handoff`) are transmitted only over encrypted connections.
- **SameSite & Origin Alignment:** Deploy frontend and backend on a compatible site/origin (or via same-origin `/api/backend` reverse proxy) so `SameSite=Lax` HttpOnly cookies and OAuth callback redirects operate without cross-site cookie blocking.
- **Explicit CORS:** Set `FRONTEND_ORIGIN` to the exact production HTTPS origin; never use wildcard `*` with `allow_credentials=True`.
- **Trusted Redirects:** OAuth callbacks redirect exclusively to trusted `FRONTEND_ORIGIN` destinations (`/auth/callback` and `/?section=settings`). Never pass raw provider errors, authorization codes, provider tokens, or `reauth_token` proofs in URLs or logs.

### Secrets, Tokens, and Replay Protection
- **No Committed Secrets:** Keep `.env` files excluded from Git; inject `SECRET_KEY`, `DATABASE_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, and `GITHUB_CLIENT_SECRET` via the runtime secret manager.
- **Access-Token Residual Lifetime:** Ordinary stateless access tokens (`exp` = 15 minutes) remain valid until expiration for non-sensitive read/query routes; sensitive account mutations (`password/set`, `password/change`, `reauthenticate`, `identities/*/link`, `DELETE /identities/*`) enforce `SensitiveSessionDep` (`sid` session-family check, `sv` security-version check, and active unrevoked `refresh_tokens` lookup).
- **Rate Limiting:** The built-in password-attempt throttle is process-local in-memory. Multi-worker or multi-replica production deployments **must** enforce distributed rate limiting at the API gateway / reverse proxy for `/api/v1/auth/*` and `/api/v1/account/*`.
- **PostgreSQL Replay Cleanup:** `consumed_security_tokens` provides durable atomic replay protection across workers and restarts. Schedule bounded cleanup periodically via:
  ```bash
  cd backend && .venv/bin/python -m app.database.maintenance purge-security-tokens
  ```

### Database Migrations & Backups
- Apply schema migrations before starting updated backend replicas: `cd backend && .venv/bin/alembic upgrade head`.
- Pre-migration custom-format backups (`~/.codeatlas_backups/codeatlas_pre_4p3_20261214_174208.dump`) were verified with `pg_restore --list`. Because the non-superuser `codeatlas` role cannot execute `CREATE EXTENSION vector` on a blank database, full restore into a fresh disposable database requires a PostgreSQL superuser to pre-create the `vector` extension (`CREATE EXTENSION IF NOT EXISTS vector;`) before running `pg_restore` as `codeatlas`.

---

## 2. Live Google & GitHub OAuth Manual Verification Checklist (Task 4Q)

### Required Local & Production Configuration
- **Environment variables:** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`, `FRONTEND_ORIGIN`.
- **Local callback URLs:**
  - Google login & linking callback: `http://localhost:8000/api/v1/auth/google/callback`
  - Google reauthentication callback: `http://localhost:8000/api/v1/account/reauthenticate/oauth/google/callback`
  - GitHub login & linking callback: `http://localhost:8000/api/v1/auth/github/callback`
  - GitHub reauthentication callback: `http://localhost:8000/api/v1/account/reauthenticate/oauth/github/callback`
- **Production callback URLs:** Replace `http://localhost:8000` with the exact HTTPS backend API origin registered in Google Cloud Console and GitHub OAuth App settings.
- **Scopes:** Google (`openid email profile`); GitHub (`read:user user:email`, strictly separated from repository import authorization).

### Google Verification Steps
1. Ordinary registration and login via `/login` -> Google OAuth -> `/auth/callback` -> `/`.
2. Existing-user Google login, logout, and subsequent login.
3. Explicit Google linking from Account Settings (`/?section=settings`) on a password-authenticated account; verify `/?section=settings&link_status=success&provider=google`.
4. Explicit Google unlinking (requires password reauthentication) and subsequent re-linking.
5. Google-only initial password setup: verify whether live Google returns `auth_time` within 300s (`google_fresh_reauth`). Confirm missing or stale `auth_time` is rejected without weakening backend assurance policy.
6. Provider cancellation on Google consent screen -> safe error banner on `/login` or `/?section=settings`.
7. Account collision: attempt linking a Google account already owned by another CodeAtlas user -> rejected with no account merge.

### GitHub Verification Steps
1. Ordinary registration and login via `/login` -> GitHub OAuth -> `/auth/callback` -> `/`.
2. Existing-user GitHub login, logout, and re-login.
3. Explicit GitHub linking from Account Settings (`password_verified` or `google_fresh_reauth`) -> verify `/?section=settings&link_status=success&provider=github`.
4. Explicit GitHub unlinking and re-linking.
5. Provider cancellation on GitHub consent screen -> safe error handling.
6. Account collision: attempt linking a GitHub account already owned by another CodeAtlas user -> rejected.
7. GitHub-only account verification: confirm normal workspace access works and self-service `Set password` / `Connect Google` remain disabled with MVP restriction notices.
8. Confirm GitHub OAuth login/linking does not request repository-write scopes or alter repository import authorization.
