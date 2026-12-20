"""FastAPI routes for the Student Document Library."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from .auth import require_authenticated_user
from .doc_ingestion import ingest_document_bytes
from .library import (
    LibraryUpdateRequest,
    LibraryUploadRequest,
    delete_library_document,
    get_library_document_content,
    list_library_documents,
    retry_library_document_extraction,
    update_library_document,
    upload_library_document,
)

import base64
import binascii
from fastapi import HTTPException
from pydantic import BaseModel, Field

library_router = APIRouter(prefix="/api/library", tags=["Document Library"])


@library_router.get("/documents")
def api_list_library_documents(
    q: str = Query(default=""),
    category: str = Query(default=""),
    sort: str = Query(default="newest"),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    return list_library_documents(user, q=q, category=category, sort=sort)


@library_router.post("/documents", status_code=201)
def api_upload_library_document(
    req: LibraryUploadRequest,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    return upload_library_document(user, req)


@library_router.patch("/documents/{doc_id}")
def api_update_library_document(
    doc_id: int,
    req: LibraryUpdateRequest,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    return update_library_document(user, doc_id, req)


@library_router.get("/documents/{doc_id}/content")
def api_get_library_document_content(
    doc_id: int,
    download: bool = Query(default=False),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> Response:
    raw_bytes, mime_type, filename = get_library_document_content(user, doc_id)
    disposition = "attachment" if download else "inline"
    return Response(
        content=raw_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@library_router.delete("/documents/{doc_id}")
def api_delete_library_document(
    doc_id: int,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    return delete_library_document(user, doc_id)


@library_router.post("/documents/{doc_id}/retry-extraction")
def api_retry_library_document_extraction(
    doc_id: int,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    return retry_library_document_extraction(user, doc_id)


class WorkspaceIngestRequest(BaseModel):
    doc_id: str = Field(..., min_length=1, max_length=40)
    filename: str = Field(..., min_length=1, max_length=160)
    content_base64: str = Field(..., min_length=1)


@library_router.post("/workspace/ingest")
def api_workspace_ingest_file(
    req: WorkspaceIngestRequest,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    """Ingest a PDF, DOCX, PNG, or JPG file directly into a Workspace record using shared ingestion."""
    b64 = req.content_base64.strip()
    if "," in b64 and b64.startswith("data:"):
        b64 = b64.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Invalid base64 file payload.")
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB limit.")
    res = ingest_document_bytes(raw_bytes, req.filename, doc_id=req.doc_id)
    return res.model_dump()
