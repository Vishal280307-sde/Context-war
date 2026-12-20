# Context War — Step 6.4 Deployment Guide

**Deployment Profile:** Single-node, single-worker (`--workers 1`) Docker container backed by persistent SQLite (WAL) + local `library_files/` volume behind HTTPS reverse proxy (Caddy example included).

---

## 1. Prerequisites
- Docker Engine & Docker Compose plugin on the target host.
- Public domain name pointing to the host for HTTPS/TLS (Let's Encrypt via Caddy).
- Strong random values for `CONTEXT_WAR_AUDIT_TOKEN` and `CONTEXT_WAR_ADMIN_TOKEN`.

---

## 2. First-Time Configuration
**Windows PowerShell:**
```powershell
Copy-Item .env.production.example .env.production
# Edit .env.production and fill CONTEXT_WAR_AUDIT_TOKEN, CONTEXT_WAR_ADMIN_TOKEN, CONTEXT_WAR_ALLOWED_ORIGINS
```
**Linux:**
```bash
cp .env.production.example .env.production
# Edit .env.production and fill mandatory secrets (chmod 600 .env.production)
chmod 600 .env.production
```
Never commit `.env.production` or bake secrets into the Docker image.

---

## 3. Build & Start
```bash
docker compose build
docker compose up -d
```
Verify container health:
```bash
docker compose ps
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```
- `/health`: lightweight liveness probe (no DB/OCR/LLM calls).
- `/ready`: readiness probe checking SQLite accessibility, persistent storage writability, and fatal config validity (returns `200` or `503`; exposes no paths/secrets).

---

## 4. Persistent Volume Mapping
`docker-compose.yml` mounts named volume `context_war_data:/app/data`, containing:
- `/app/data/context_war.db` (+ `-wal` / `-shm`)
- `/app/data/library_files/` (uploaded documents isolated per user)
- `/app/data/backups/` (timestamped backup archives)

Data survives container stops, restarts, and image upgrades.

---

## 5. Reverse Proxy & HTTPS
Use `deploy/Caddyfile.example` (replace `your-domain.example.edu` with your real domain). Caddy provides:
- Automatic TLS provisioning and renewal.
- Automatic HTTP → HTTPS redirect.
- `16 MB` request body limit (accommodating 10 MB uploads + JSON/base64 overhead).
- `X-Forwarded-Proto` and `X-Real-IP` headers matching Uvicorn's `--proxy-headers`.

---

## 6. Coordinated Backup & Restore
`backend/coordinated_backup.py` bundles SQLite online snapshot + `library_files/` + SHA-256 `manifest.json` into a single `.tar.gz` archive (keeping `backend/backup_restore.py` intact):

```bash
# Create a coordinated backup inside the container
docker compose exec context-war python -c "from backend.coordinated_backup import create_coordinated_backup; print(create_coordinated_backup())"

# Copy backup off-host (Linux example)
docker cp context-war:/app/data/backups/<archive_file>.tar.gz ./offsite-backups/
```

**Restore Procedure (STOP active writers first):**
```bash
docker compose stop context-war
# Run one-off restore against the mounted volume (creates .pre_restore_<ts>.bak rollback copy)
docker compose run --rm --no-deps context-war python -c "from pathlib import Path; from backend.coordinated_backup import restore_coordinated_backup; print(restore_coordinated_backup(Path('/app/data/backups/<archive>.tar.gz'), Path('/app/data/context_war.db'), Path('/app/data/library_files')))"
docker compose start context-war
```

---

## 7. Upgrade & Rollback
- **Upgrade:** Take a coordinated backup → `git pull` → `docker compose build` → `docker compose up -d` → verify `/ready`.
- **Rollback:** Stop container → restore previous image tag or `.pre_restore_<ts>.bak` DB backup → `docker compose up -d`.

---

## 8. Known Limitations
- Single Uvicorn worker is required while SQLite is used (`--workers 1`).
- Rate limiting, ingestion cache, and OCR semaphore are process-local.
- Cloud off-host backup upload is not bundled; schedule off-host archival of `/app/data/backups/` via host cron/object-storage CLI.
