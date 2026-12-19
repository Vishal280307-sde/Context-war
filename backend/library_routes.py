"""FastAPI routes for the Student Document Library."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from .auth import require_authenticated_user
from .library import (
    LibraryUpdateRequest,
    LibraryUploadRequest,
    delete_library_document,
    get_library_document_content,
    list_library_documents,
    update_library_document,
    upload_library_document,
)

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
