# KIP R3.2 — Functional Product Recovery Report

**Branch:** `release/kip-v2.0`
**Date:** 2026-12-06

---

## 1. Confirmed Root Causes & Fixes
1. **HTTP 403 on Document Upload & Manual Credentials:**
   - **Root Cause:** `frontend-web` had no one-click workspace provisioning endpoint, so users had to manually enter `workspace_id` and `token` (and unprovisioned/arbitrary credentials were rejected with HTTP 403 by `WorkspaceRegistry.verify_token()`).
   - **Fix:** Added `allow_local_provisioning: bool = False` in `backend/app/core/config.py` and `POST /api/v1/workspaces/local` in `backend/app/api/v1/workspaces.py` (restricted to loopback addresses when `allow_local_provisioning=True`, never exposing `ADMIN_API_KEY`). Added First-Launch Onboarding card in `frontend-web/src/app/App.tsx` with workspace name input (`"My Knowledge Workspace"`), one-click **Create Workspace** (no password-style fields), `localStorage` session persistence validated on startup, and human-readable error messages in `frontend-web/src/services/api.ts`.
2. **Local Deployment Profile & 100 MiB Limit:**
   - Updated `LOCAL_PROFILE` in `backend/app/core/config.py` to `max_upload_bytes = 100 * 1024 * 1024` (100 MiB) and `max_workspace_bytes = 1024 * 1024 * 1024` (1 GiB).
   - Created `scripts/start-dev.ps1` setting `DEPLOYMENT_PROFILE=local` and `ALLOW_LOCAL_PROVISIONING=true`, starting FastAPI + Vite cleanly.

## 2. Verification Results
- **Ruff:** `ruff check backend tests evaluation scripts` & `ruff format --check backend tests evaluation scripts` passed (`162 files already formatted`).
- **Frontend Build (`npm run build`):** `tsc -b && vite build` passed.
- **Full Pytest Suite:** 477 passed, 3 warnings (including `test_local_workspace_provisioning_endpoint`).
- **Browser E2E & Screenshots:** Blocked in this environment (Chrome DevTools remote debugging unavailable).
