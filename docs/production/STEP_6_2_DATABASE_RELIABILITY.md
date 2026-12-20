# Context War — Step 6.2 Database Reliability Report

**Branch:** `feature/step-5a-integration-hardening`  
**Starting Commit:** `37a1b2b`  
**Scope:** Centralized SQLite configuration, connection hardening, versioned migrations, atomic file writes, online backup/restore utility, lightweight diagnostics, and automated concurrency/recovery tests.

---

## 1. Initial Database Architecture & Problems Discovered
Prior to Step 6.2, five backend modules (`storage.py`, `auth.py`, `library.py`, `observability.py`, `replay.py`) independently defined `DB_PATH`, called `sqlite3.connect()` with default pragmas, and executed `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE` on every request connection:
- **No `PRAGMA journal_mode=WAL`** (risk of reader/writer lock contention).
- **No `PRAGMA busy_timeout`** (immediate `database is locked` failure under concurrent writes).
- **No `PRAGMA foreign_keys=ON`** (SQLite did not enforce declared foreign keys).
- **No env-configurable database path** (hardcoded `data/context_war.db` duplicated across modules).
- **No versioned migration table** or protection against unsupported future schemas.
- **No online backup/restore utility** or integrity verification.
- **Non-atomic binary upload writes** in `backend/library.py` (`disk_path.write_bytes`).
- **Static `"sqlite_storage": "ready"`** in `GET /api/observability/health`.

---

## 2. Centralized Configuration (`backend/db.py`)
- Added `get_db_path()` supporting `CONTEXT_WAR_DB_PATH` (relative paths resolved consistently against `PROJECT_ROOT`; defaults to `data/context_war.db`).
- Re-exported `DB_PATH` across `storage.py`, `auth.py`, `library.py`, `observability.py`, and `replay.py` for full backward compatibility.
- Centralized connection creation via `connect()`, initialized once per resolved path under a thread lock (`_INIT_LOCK`).

---

## 3. SQLite Connection Settings & Rationale
Applied on **every** connection returned by `backend.db.connect()`:
- `PRAGMA journal_mode = WAL` (initialized & verified once per DB path): allows concurrent readers while a writer commits without blocking reads. *Limitation: SQLite still allows only one active writer at a time.*
- `PRAGMA foreign_keys = ON`: enforces relational integrity (`users.org_id`, `sessions.user_id`, `verification_tokens.user_id`).
- `PRAGMA busy_timeout = 5000` (configurable via `CONTEXT_WAR_DB_BUSY_TIMEOUT_MS`): waits up to 5 seconds on brief write-lock contention instead of failing immediately.
- `PRAGMA synchronous = NORMAL`: SQLite's recommended safe paired default with WAL (crash-safe against process crashes; avoids excessive fsync stalls).
- `timeout = 10.0` (configurable via `CONTEXT_WAR_DB_CONNECT_TIMEOUT_S`).

---

## 4. Versioned Migration Architecture
- Tracked in `schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)`.
- Executes pending migrations inside explicit transactions (`BEGIN` / `COMMIT` / `ROLLBACK`) once at initialization — normal API requests do **not** run DDL.
- Rejects unsupported future schema versions (`max(applied) > LATEST_SCHEMA_VERSION`) with a clear `RuntimeError`.
- **Migrations defined:**
  - `v1` (`baseline_schema`): creates all 9 existing tables (`cases`, `organizations`, `users`, `sessions`, `verification_tokens`, `auth_audit_logs`, `library_documents`, `telemetry_events`, `decision_runs`), adopts legacy databases missing columns (`cases.owner_user_id`, `cases.org_id`, `library_documents.extraction_status`, `detected_category`, `extraction_json`) **without dropping existing data**, and ensures existing library indexes.
  - `v2` (`query_pattern_indexes`): adds non-destructive lookup indexes (`idx_cases_case_id`, `idx_cases_scope`, `idx_decision_runs_case_id`, `idx_telemetry_created_at`, `idx_sessions_user_id`).

---

## 5. Transaction & File-Storage Integrity
- `backend/library.py` binary uploads now write to a hidden temp file (`.{disk_name}.tmp`) and atomically swap via `os.replace`, cleaning up on error so interrupted uploads cannot leave truncated files.
- `backend/main.py` `/api/observability/health` now calls lightweight `get_db_diagnostics(deep_integrity=False)` (`SELECT 1`, schema version, WAL mode, FK enforcement, busy timeout) without exposing filesystem paths or SQL statements.

---

## 6. Backup & Restore Operator Guide (`backend/backup_restore.py`)
Uses SQLite's native online backup API (`sqlite3.Connection.backup`), safe while the app serves requests in WAL mode:

```bash
# Create a timestamped, integrity-verified online backup (defaults to data/backups/)
python -m backend.backup_restore backup

# Restore a verified backup into a target DB path (STOP active writers before restoring live DB)
python -m backend.backup_restore restore --backup data/backups/context_war_backup_<TS>.db --target data/context_war.db
```

- Configurable destination via `CONTEXT_WAR_BACKUP_DIR`.
- Timestamped filenames prevent overwriting existing valid backups.
- Both backup creation and restore enforce `PRAGMA integrity_check == "ok"`; corrupt backups are rejected before touching the target DB.
- Restore removes stale `-wal`/`-shm` companions and atomically swaps via `os.replace`.
- **Important:** Back up `data/library_files/` alongside the SQLite backup so uploaded academic documents remain recoverable with their DB rows.

---

## 7. Automated Test Results
- New isolated test suite: `tests/test_step6_2_db_reliability.py` (6 tests, all using `tmp_path`, never touching the real user DB):
  - `test_connection_pragmas_and_wal_mode` — PASS (verifies WAL, FK=1, busy_timeout=5000, synchronous=NORMAL, FK violation raises `IntegrityError`)
  - `test_legacy_db_adoption_preserves_data_and_is_idempotent` — PASS
  - `test_unsupported_future_schema_version_rejected` — PASS
  - `test_concurrent_readers_writers_and_rollback` — PASS (8 threads: 25 concurrent writes + 15 concurrent reads, 0 errors, mid-transaction rollback verified, passive WAL checkpoint verified)
  - `test_online_backup_restore_and_corrupt_rejection` — PASS (online backup with open source connection, integrity verified, restored into separate DB, corrupt file rejected)
  - `test_db_diagnostics_and_health_endpoint_no_path_leak` — PASS
- Full regression suite:
  - `pytest -p no:cacheprovider -q tests` → **`246 passed, 1 warning in 34.29s`**

---

## 8. Files Modified & Added
- Added: `backend/db.py`, `backend/backup_restore.py`, `tests/test_step6_2_db_reliability.py`, `docs/production/STEP_6_2_DATABASE_RELIABILITY.md`
- Updated: `backend/storage.py`, `backend/auth.py`, `backend/library.py`, `backend/observability.py`, `backend/replay.py`, `backend/main.py`
- Preserved untouched: `evaluator.py`, `resolver.py`, `optimizer.py`, `proof_validator.py`, benchmark ground truth, frontend, API response contracts, and existing `data/context_war.db`.

---

## 9. Remaining SQLite Limitations & PostgreSQL Criteria
- SQLite remains single-writer per database file; it is appropriate for single-node campus/pilot deployments with WAL + `busy_timeout=5000`.
- **Consider migrating to PostgreSQL** when deploying multiple application nodes/replicas, sustaining heavy concurrent document ingestion, or requiring managed point-in-time recovery (PITR).
- Real-world production backup retention scheduling and automated off-host upload of `data/backups/` + `data/library_files/` are **NOT** yet wired (recommended for Step 6.4).
