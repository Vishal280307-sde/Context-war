# Context War — Operational Release Readiness Handover

## Architecture Summary
- **Backend:** FastAPI (single Uvicorn worker `--workers 1`), SQLite (`WAL`, `busy_timeout=5000`, `foreign_keys=ON`, versioned migrations in `backend/db.py`).
- **Storage:** `data/context_war.db` + `data/library_files/` + `data/backups/` (mounted at `/app/data` in Docker).
- **Frontend:** Vanilla JS SPA served by FastAPI with SHA-256 `?v=<hash>` cache-busting.
- **AI / OCR:** Optional Gemini/OpenAI with deterministic NLP fallback; local RapidOCR with `30s` timeout & `2`-slot concurrency bound.

## Quick Deployment Prerequisites
1. Copy `.env.production.example` → `.env.production` (never commit!).
2. Fill mandatory secrets: `CONTEXT_WAR_AUDIT_TOKEN`, `CONTEXT_WAR_ADMIN_TOKEN`, `CONTEXT_WAR_ALLOWED_ORIGINS`.
3. Optionally configure `GEMINI_API_KEY` / `OPENAI_API_KEY` and `SMTP_*`.
4. Replace domain placeholder in `deploy/Caddyfile.example` for HTTPS/TLS termination.

## Startup & Verification Commands
```bash
docker compose build
docker compose up -d
curl -fsS http://127.0.0.1:8000/health   # Liveness (no DB/OCR/LLM)
curl -fsS http://127.0.0.1:8000/ready    # Readiness (200/503: DB, disk, fatal config)
curl -fsS http://127.0.0.1:8000/api/observability/health
curl -fsS http://127.0.0.1:8000/api/observability/metrics
```

## Backup & Restore
```bash
# Coordinated backup (SQLite snapshot + library_files + SHA-256 manifest)
docker compose exec context-war python -c "from backend.coordinated_backup import create_coordinated_backup; print(create_coordinated_backup())"

# Restore (stop active writers first; creates .pre_restore_<ts>.bak rollback copy)
docker compose stop context-war
docker compose run --rm --no-deps context-war python -c "from pathlib import Path; from backend.coordinated_backup import restore_coordinated_backup; print(restore_coordinated_backup(Path('/app/data/backups/<archive>.tar.gz'), Path('/app/data/context_war.db'), Path('/app/data/library_files')))"
docker compose start context-war
```

## Operational Notes
- All responses include `X-Request-ID` for log correlation.
- Structured JSON logs & deduplicated alerts are emitted to stdout.
- Back up `/app/data/backups/` off-host on a schedule (no cloud SDK bundled).
- Detailed history & blockers: `docs/production/STEP_6_7_FINAL_ACCEPTANCE_REPORT.md`.
