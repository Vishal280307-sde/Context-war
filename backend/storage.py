"""SQLite persistence for analyzed cases, tenant isolation, and dashboard metrics."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "context_war.db"


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            question TEXT NOT NULL,
            decision TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            doc_count INTEGER NOT NULL,
            analysis_json TEXT NOT NULL,
            documents_json TEXT NOT NULL,
            owner_user_id INTEGER,
            org_id INTEGER,
            created_at TEXT NOT NULL
        )
        """
    )
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(cases)").fetchall()}
    if "owner_user_id" not in cols:
        conn.execute("ALTER TABLE cases ADD COLUMN owner_user_id INTEGER")
    if "org_id" not in cols:
        conn.execute("ALTER TABLE cases ADD COLUMN org_id INTEGER")
    conn.commit()
    return conn


def save_case_result(
    case_id: str,
    question: str,
    decision: str,
    evidence: list[str],
    documents: list[dict[str, Any]],
    analysis_dict: dict[str, Any],
    owner_user_id: Optional[int] = None,
    org_id: Optional[int] = None,
) -> None:
    conn = _get_conn()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO cases (
                case_id, question, decision, evidence_json, doc_count,
                analysis_json, documents_json, owner_user_id, org_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                question,
                decision,
                json.dumps(evidence),
                len(documents),
                json.dumps(analysis_dict),
                json.dumps(documents),
                owner_user_id,
                org_id,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _scope_clause(user: Optional[dict[str, Any]]) -> tuple[str, tuple[Any, ...]]:
    if user is None:
        return "WHERE owner_user_id IS NULL AND org_id IS NULL", ()
    if user.get("org_id"):
        return "WHERE org_id = ?", (user["org_id"],)
    return "WHERE owner_user_id = ? AND org_id IS NULL", (user["id"],)


def get_dashboard_summary(
    limit: int = 12, user: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    conn = _get_conn()
    try:
        where_sql, params = _scope_clause(user)
        rows = conn.execute(
            f"SELECT id, case_id, question, decision, evidence_json, doc_count, created_at FROM cases {where_sql} ORDER BY id DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
        counts_rows = conn.execute(
            f"SELECT decision, COUNT(*) as cnt FROM cases {where_sql} GROUP BY decision",
            params,
        ).fetchall()

        counts = {"eligible": 0, "ineligible": 0, "insufficient_info": 0}
        for r in counts_rows:
            counts[r["decision"]] = r["cnt"]

        total = sum(counts.values())
        recent = [
            {
                "id": r["id"],
                "case_id": r["case_id"],
                "question": r["question"],
                "decision": r["decision"],
                "evidence": json.loads(r["evidence_json"]),
                "doc_count": r["doc_count"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return {
            "stats": {
                "total": total,
                "eligible": counts["eligible"],
                "ineligible": counts["ineligible"],
                "insufficient_info": counts["insufficient_info"],
            },
            "recent_cases": recent,
        }
    finally:
        conn.close()


def user_can_access_row(row: sqlite3.Row, user: Optional[dict[str, Any]]) -> bool:
    row_owner = row["owner_user_id"]
    row_org = row["org_id"]
    if row_owner is None and row_org is None:
        return True
    if user is None:
        return False
    if row_org is not None:
        return user.get("org_id") == row_org
    return user.get("id") == row_owner


def get_case_by_case_id(
    case_id: str, user: Optional[dict[str, Any]] = None
) -> dict[str, Any] | None:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM cases WHERE case_id = ? ORDER BY id DESC LIMIT 1", (case_id,)
        ).fetchone()
        if not row:
            return None
        if not user_can_access_row(row, user):
            return {"_forbidden": True}
        return {
            "id": row["id"],
            "case_id": row["case_id"],
            "question": row["question"],
            "decision": row["decision"],
            "evidence": json.loads(row["evidence_json"]),
            "documents": json.loads(row["documents_json"]),
            "analysis": json.loads(row["analysis_json"]),
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def get_case_by_id(
    record_id: int, user: Optional[dict[str, Any]] = None
) -> dict[str, Any] | None:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM cases WHERE id = ?", (record_id,)
        ).fetchone()
        if not row:
            return None
        if not user_can_access_row(row, user):
            return {"_forbidden": True}
        return {
            "id": row["id"],
            "case_id": row["case_id"],
            "question": row["question"],
            "decision": row["decision"],
            "evidence": json.loads(row["evidence_json"]),
            "documents": json.loads(row["documents_json"]),
            "analysis": json.loads(row["analysis_json"]),
            "created_at": row["created_at"],
        }
    finally:
        conn.close()
