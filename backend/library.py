"""Personal Student Document Library storage, validation, and owner-isolated CRUD."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from .doc_ingestion import ingest_document_bytes, validate_file_signature
from .storage import DB_PATH

LIBRARY_FILES_DIR = Path(__file__).resolve().parent.parent / "data" / "library_files"
MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB

DEFAULT_CATEGORIES: list[str] = [
    "Academic Transcripts",
    "Semester Mark Sheets",
    "Class 10 Mark Sheet",
    "Class 12 Mark Sheet",
    "Degree Certificates",
    "Bonafide Certificates",
    "Internship Certificates",
    "Course Completion Certificates",
    "Identity Documents",
    "Other Academic Documents",
]

ALLOWED_EXTENSIONS: dict[str, tuple[str, set[str]]] = {
    ".pdf": ("PDF", {"application/pdf", "application/octet-stream", ""}),
    ".doc": (
        "DOC",
        {"application/msword", "application/octet-stream", ""},
    ),
    ".docx": (
        "DOCX",
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/zip",
            "application/octet-stream",
            "",
        },
    ),
    ".jpg": ("JPG", {"image/jpeg", "image/jpg", "application/octet-stream", ""}),
    ".jpeg": ("JPG", {"image/jpeg", "image/jpg", "application/octet-stream", ""}),
    ".png": ("PNG", {"image/png", "application/octet-stream", ""}),
}

DEFAULT_MIME_FOR_TYPE: dict[str, str] = {
    "PDF": "application/pdf",
    "DOC": "application/msword",
    "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "JPG": "image/jpeg",
    "PNG": "image/png",
}


class LibraryUploadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    category: str = Field(default="Other Academic Documents", min_length=1, max_length=60)
    mime_type: str = Field(default="", max_length=140)
    content_base64: str = Field(..., min_length=1)
    extracted_text: Optional[str] = Field(default=None, max_length=15000)

    @field_validator("name", "category")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Value must not be blank.")
        return cleaned


class LibraryUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    extracted_text: Optional[str] = Field(default=None, max_length=15000)

    @field_validator("name", "category")
    @classmethod
    def strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Value must not be blank.")
        return cleaned


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS library_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_user_id INTEGER NOT NULL,
            doc_code TEXT NOT NULL,
            name TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            category TEXT NOT NULL,
            file_type TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            storage_rel_path TEXT NOT NULL,
            verification_status TEXT NOT NULL DEFAULT 'Unverified',
            extracted_text TEXT NOT NULL DEFAULT '',
            extraction_status TEXT NOT NULL DEFAULT 'pending',
            detected_category TEXT NOT NULL DEFAULT 'Unknown / Unclassified',
            extraction_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(library_documents)").fetchall()}
    if "extraction_status" not in cols:
        conn.execute("ALTER TABLE library_documents ADD COLUMN extraction_status TEXT NOT NULL DEFAULT 'pending'")
    if "detected_category" not in cols:
        conn.execute("ALTER TABLE library_documents ADD COLUMN detected_category TEXT NOT NULL DEFAULT 'Unknown / Unclassified'")
    if "extraction_json" not in cols:
        conn.execute("ALTER TABLE library_documents ADD COLUMN extraction_json TEXT NOT NULL DEFAULT '{}'")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_library_owner ON library_documents(owner_user_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_library_owner_hash ON library_documents(owner_user_id, content_hash)"
    )
    conn.commit()
    return conn


def _safe_filename(raw_name: str) -> str:
    base = Path(raw_name).name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", base).strip()
    return cleaned or "document"


def _extract_best_effort_text(
    raw_bytes: bytes, file_type: str, doc_name: str, category: str
) -> str:
    """Produce a concise fallback or printable text snippet for case attachment."""
    if file_type == "PDF":
        # Look for readable ASCII text runs inside uncompressed PDF streams
        ascii_runs = re.findall(rb"[A-Za-z0-9][A-Za-z0-9 ,.:;/%()\-]{6,}", raw_bytes)
        useful = [
            r.decode("ascii", errors="ignore").strip()
            for r in ascii_runs
            if not r.startswith((b"obj", b"endobj", b"stream", b"Filter", b"FlateDecode", b"Type", b"Font"))
        ]
        snippet = " ".join(useful[:20])[:1200].strip()
        if snippet:
            return f"Academic Record ({category}) - {doc_name}: {snippet}"
    return (
        f"Student Uploaded Academic Document: {doc_name} | "
        f"Category: {category} | Format: {file_type} | Status: Unverified"
    )


def _serialize_row(row: sqlite3.Row) -> dict[str, Any]:
    try:
        ext_info = json.loads(row["extraction_json"]) if row["extraction_json"] else {}
    except (json.JSONDecodeError, TypeError):
        ext_info = {}
    return {
        "id": row["id"],
        "doc_code": row["doc_code"],
        "name": row["name"],
        "original_filename": row["original_filename"],
        "category": row["category"],
        "file_type": row["file_type"],
        "mime_type": row["mime_type"],
        "size_bytes": row["size_bytes"],
        "content_hash": row["content_hash"],
        "verification_status": row["verification_status"],
        "extracted_text": row["extracted_text"],
        "extraction_status": row["extraction_status"],
        "detected_category": row["detected_category"],
        "extraction_details": ext_info,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def upload_library_document(
    user: dict[str, Any], req: LibraryUploadRequest
) -> dict[str, Any]:
    safe_name = _safe_filename(req.name)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format. Allowed formats: PDF, DOC, DOCX, JPG, PNG.",
        )

    file_type, allowed_mimes = ALLOWED_EXTENSIONS[ext]
    mime_clean = (req.mime_type or "").split(";")[0].strip().lower()
    if mime_clean and mime_clean not in allowed_mimes:
        raise HTTPException(
            status_code=400,
            detail=f"MIME type '{mime_clean}' does not match {file_type} file.",
        )
    resolved_mime = mime_clean or DEFAULT_MIME_FOR_TYPE[file_type]

    b64_payload = req.content_base64.strip()
    if "," in b64_payload and b64_payload.startswith("data:"):
        b64_payload = b64_payload.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(b64_payload, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Invalid base64 file payload.")

    size_bytes = len(raw_bytes)
    if size_bytes == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if size_bytes > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File exceeds the 10 MB maximum upload limit.",
        )

    sig_ok, sig_msg = validate_file_signature(raw_bytes, safe_name)
    if not sig_ok:
        raise HTTPException(status_code=400, detail=sig_msg)

    content_hash = hashlib.sha256(raw_bytes).hexdigest()
    owner_id = int(user["id"])

    conn = _get_conn()
    try:
        dup = conn.execute(
            "SELECT id, name FROM library_documents WHERE owner_user_id = ? AND content_hash = ?",
            (owner_id, content_hash),
        ).fetchone()
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate file already exists in your library: '{dup['name']}'.",
            )

        owner_dir = LIBRARY_FILES_DIR / f"user_{owner_id}"
        owner_dir.mkdir(parents=True, exist_ok=True)
        disk_name = f"{uuid.uuid4().hex}{ext}"
        disk_path = owner_dir / disk_name
        disk_path.write_bytes(raw_bytes)
        rel_path = f"user_{owner_id}/{disk_name}"

        now = datetime.now(timezone.utc).isoformat()
        ingested = ingest_document_bytes(raw_bytes, safe_name, doc_id="LIB-PENDING")
        extracted = (
            req.extracted_text.strip()
            if req.extracted_text and req.extracted_text.strip()
            else (
                ingested.extracted_summary_for_case.strip()
                or f"Uploaded {file_type} document: {safe_name} (status: {ingested.extraction_status})"
            )
        )
        ext_json_str = json.dumps(
            {
                "extraction_method": ingested.extraction_method,
                "validation_status": ingested.validation_status,
                "ocr_confidence": ingested.ocr_confidence,
                "classification": ingested.classification.model_dump(),
                "academic_fields": ingested.academic_fields.model_dump(),
                "policy_fields": ingested.policy_fields.model_dump(),
                "certificate_fields": ingested.certificate_fields.model_dump(),
                "evidence_traces": [t.model_dump() for t in ingested.evidence_traces],
                "review_reasons": ingested.review_reasons,
                "errors": ingested.errors,
                "page_count": len(ingested.pages),
            }
        )

        cur = conn.execute(
            """
            INSERT INTO library_documents (
                owner_user_id, doc_code, name, original_filename, category,
                file_type, mime_type, size_bytes, content_hash, storage_rel_path,
                verification_status, extracted_text, extraction_status, detected_category,
                extraction_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Unverified', ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_id,
                "LIB-PENDING",
                safe_name,
                safe_name,
                req.category,
                file_type,
                resolved_mime,
                size_bytes,
                content_hash,
                rel_path,
                extracted,
                ingested.extraction_status,
                ingested.classification.predicted_category,
                ext_json_str,
                now,
                now,
            ),
        )
        new_id = cur.lastrowid
        doc_code = f"LIB-{new_id:03d}"
        ext_json_str = ext_json_str.replace('"LIB-PENDING"', json.dumps(doc_code))
        conn.execute(
            "UPDATE library_documents SET doc_code = ?, extraction_json = ? WHERE id = ?",
            (doc_code, ext_json_str, new_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM library_documents WHERE id = ?", (new_id,)
        ).fetchone()
        return _serialize_row(row)
    finally:
        conn.close()


def list_library_documents(
    user: dict[str, Any],
    q: str = "",
    category: str = "",
    sort: str = "newest",
) -> dict[str, Any]:
    owner_id = int(user["id"])
    conn = _get_conn()
    try:
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM library_documents WHERE owner_user_id = ?",
            (owner_id,),
        ).fetchone()
        total_count = int(total_row["cnt"]) if total_row else 0

        clauses = ["owner_user_id = ?"]
        params: list[Any] = [owner_id]
        if q.strip():
            like = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(name) LIKE ? OR LOWER(original_filename) LIKE ? OR LOWER(doc_code) LIKE ?)"
            )
            params.extend([like, like, like])
        if category.strip() and category.strip().lower() != "all":
            clauses.append("category = ?")
            params.append(category.strip())

        order_sql = "id DESC"
        if sort == "oldest":
            order_sql = "id ASC"
        elif sort == "alpha":
            order_sql = "LOWER(name) ASC, id DESC"

        where_sql = " AND ".join(clauses)
        rows = conn.execute(
            f"SELECT * FROM library_documents WHERE {where_sql} ORDER BY {order_sql}",
            tuple(params),
        ).fetchall()

        cat_rows = conn.execute(
            "SELECT DISTINCT category FROM library_documents WHERE owner_user_id = ? ORDER BY category ASC",
            (owner_id,),
        ).fetchall()
        custom_cats = [r["category"] for r in cat_rows if r["category"] not in DEFAULT_CATEGORIES]

        return {
            "total": total_count,
            "filtered_count": len(rows),
            "categories": DEFAULT_CATEGORIES + custom_cats,
            "documents": [_serialize_row(r) for r in rows],
        }
    finally:
        conn.close()


def _get_owned_row(conn: sqlite3.Connection, doc_id: int, owner_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM library_documents WHERE id = ?", (doc_id,)
    ).fetchone()
    if not row or int(row["owner_user_id"]) != owner_id:
        raise HTTPException(status_code=404, detail="Library document not found.")
    return row


def update_library_document(
    user: dict[str, Any], doc_id: int, req: LibraryUpdateRequest
) -> dict[str, Any]:
    owner_id = int(user["id"])
    conn = _get_conn()
    try:
        row = _get_owned_row(conn, doc_id, owner_id)
        new_name = _safe_filename(req.name) if req.name is not None else row["name"]
        new_cat = req.category if req.category is not None else row["category"]
        new_text = (
            req.extracted_text.strip()
            if req.extracted_text is not None
            else row["extracted_text"]
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE library_documents
            SET name = ?, category = ?, extracted_text = ?, updated_at = ?
            WHERE id = ? AND owner_user_id = ?
            """,
            (new_name, new_cat, new_text, now, doc_id, owner_id),
        )
        conn.commit()
        updated = _get_owned_row(conn, doc_id, owner_id)
        return _serialize_row(updated)
    finally:
        conn.close()


def get_library_document_content(
    user: dict[str, Any], doc_id: int
) -> tuple[bytes, str, str]:
    owner_id = int(user["id"])
    conn = _get_conn()
    try:
        row = _get_owned_row(conn, doc_id, owner_id)
        file_path = (LIBRARY_FILES_DIR / row["storage_rel_path"]).resolve()
        root_dir = LIBRARY_FILES_DIR.resolve()
        if not str(file_path).startswith(str(root_dir)) or not file_path.is_file():
            raise HTTPException(status_code=404, detail="Document file is missing from storage.")
        return file_path.read_bytes(), row["mime_type"], row["name"]
    finally:
        conn.close()


def delete_library_document(user: dict[str, Any], doc_id: int) -> dict[str, Any]:
    owner_id = int(user["id"])
    conn = _get_conn()
    try:
        row = _get_owned_row(conn, doc_id, owner_id)
        file_path = (LIBRARY_FILES_DIR / row["storage_rel_path"]).resolve()
        root_dir = LIBRARY_FILES_DIR.resolve()
        if str(file_path).startswith(str(root_dir)) and file_path.is_file():
            os.remove(file_path)
        conn.execute(
            "DELETE FROM library_documents WHERE id = ? AND owner_user_id = ?",
            (doc_id, owner_id),
        )
        conn.commit()
        return {"deleted": True, "id": doc_id}
    finally:
        conn.close()


def retry_library_document_extraction(user: dict[str, Any], doc_id: int) -> dict[str, Any]:
    """Re-run multi-format extraction & OCR on an owned library document without cache."""
    owner_id = int(user["id"])
    conn = _get_conn()
    try:
        row = _get_owned_row(conn, doc_id, owner_id)
        file_path = (LIBRARY_FILES_DIR / row["storage_rel_path"]).resolve()
        root_dir = LIBRARY_FILES_DIR.resolve()
        if not str(file_path).startswith(str(root_dir)) or not file_path.is_file():
            raise HTTPException(status_code=404, detail="Document file is missing from storage.")
        raw_bytes = file_path.read_bytes()
        ingested = ingest_document_bytes(
            raw_bytes, row["original_filename"], doc_id=row["doc_code"], use_cache=False
        )
        ext_json_str = json.dumps(
            {
                "extraction_method": ingested.extraction_method,
                "validation_status": ingested.validation_status,
                "ocr_confidence": ingested.ocr_confidence,
                "classification": ingested.classification.model_dump(),
                "academic_fields": ingested.academic_fields.model_dump(),
                "policy_fields": ingested.policy_fields.model_dump(),
                "certificate_fields": ingested.certificate_fields.model_dump(),
                "evidence_traces": [t.model_dump() for t in ingested.evidence_traces],
                "review_reasons": ingested.review_reasons,
                "errors": ingested.errors,
                "page_count": len(ingested.pages),
            }
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE library_documents
            SET extracted_text = ?, extraction_status = ?, detected_category = ?,
                extraction_json = ?, updated_at = ?
            WHERE id = ? AND owner_user_id = ?
            """,
            (
                ingested.extracted_summary_for_case,
                ingested.extraction_status,
                ingested.classification.predicted_category,
                ext_json_str,
                now,
                doc_id,
                owner_id,
            ),
        )
        conn.commit()
        updated = _get_owned_row(conn, doc_id, owner_id)
        return _serialize_row(updated)
    finally:
        conn.close()
