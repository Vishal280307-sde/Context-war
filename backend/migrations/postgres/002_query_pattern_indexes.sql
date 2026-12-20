-- Context War PostgreSQL Migration 002: Query Pattern Indexes
-- Mirrors backend/db.py SQLite v2 indexes without destructive changes.

CREATE INDEX IF NOT EXISTS idx_cases_case_id ON cases(case_id);
CREATE INDEX IF NOT EXISTS idx_cases_scope ON cases(owner_user_id, org_id);
CREATE INDEX IF NOT EXISTS idx_decision_runs_case_id ON decision_runs(case_id);
CREATE INDEX IF NOT EXISTS idx_telemetry_created_at ON telemetry_events(created_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
