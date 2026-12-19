"""Automated tests for the Student Document Library API & owner isolation."""

from __future__ import annotations

import base64
import secrets

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def _register_and_login_student(prefix: str = "libstudent") -> dict[str, str]:
    email = f"{prefix}_{secrets.token_hex(4)}@example.edu"
    pw = "StrongPass123!"
    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Ananya Rao",
            "email": email,
            "password": pw,
            "confirm_password": pw,
            "institution": "National Institute",
            "designation": "Student",
        },
    )
    assert reg.status_code == 200
    tok = reg.json()["dev_verification_token"]
    ver = client.post("/api/auth/verify-email", json={"token": tok})
    assert ver.status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": pw, "account_type": "INDIVIDUAL"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_library_requires_auth():
    res = client.get("/api/library/documents")
    assert res.status_code == 401


def test_library_upload_validation_duplicates_and_crud():
    headers_a = _register_and_login_student("student_a")
    headers_b = _register_and_login_student("student_b")

    # 1. Reject unsupported format
    bad_ext = client.post(
        "/api/library/documents",
        headers=headers_a,
        json={
            "name": "malware.exe",
            "category": "Other Academic Documents",
            "content_base64": base64.b64encode(b"MZ").decode(),
        },
    )
    assert bad_ext.status_code == 400

    # 2. Reject empty file
    empty_res = client.post(
        "/api/library/documents",
        headers=headers_a,
        json={
            "name": "empty.pdf",
            "category": "Academic Transcripts",
            "content_base64": base64.b64encode(b"").decode(),
        },
    )
    assert empty_res.status_code in (400, 422)

    # 3. Upload valid PDF & PNG
    pdf_bytes = b"%PDF-1.4\nStudent Ananya Rao CGPA 8.4 Zero Backlogs\n%%EOF"
    up_pdf = client.post(
        "/api/library/documents",
        headers=headers_a,
        json={
            "name": "Semester_6_Transcript.pdf",
            "category": "Academic Transcripts",
            "mime_type": "application/pdf",
            "content_base64": base64.b64encode(pdf_bytes).decode(),
        },
    )
    assert up_pdf.status_code == 201
    doc1 = up_pdf.json()
    assert doc1["doc_code"].startswith("LIB-")
    assert doc1["file_type"] == "PDF"
    assert doc1["verification_status"] == "Unverified"

    # 4. Duplicate SHA-256 rejected for same user
    dup_res = client.post(
        "/api/library/documents",
        headers=headers_a,
        json={
            "name": "Copy_Transcript.pdf",
            "category": "Academic Transcripts",
            "mime_type": "application/pdf",
            "content_base64": base64.b64encode(pdf_bytes).decode(),
        },
    )
    assert dup_res.status_code == 409

    # Upload PNG with custom category
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    up_png = client.post(
        "/api/library/documents",
        headers=headers_a,
        json={
            "name": "Alpha_Internship.png",
            "category": "Hackathon Awards",
            "mime_type": "image/png",
            "content_base64": base64.b64encode(png_bytes).decode(),
        },
    )
    assert up_png.status_code == 201
    doc2 = up_png.json()

    # 5. List, search, filter, sort
    listed = client.get("/api/library/documents?sort=alpha", headers=headers_a)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    assert body["documents"][0]["name"] == "Alpha_Internship.png"
    assert "Hackathon Awards" in body["categories"]

    filtered = client.get("/api/library/documents?q=Semester", headers=headers_a)
    assert filtered.status_code == 200
    assert len(filtered.json()["documents"]) == 1

    # 6. Rename & re-categorize
    patched = client.patch(
        f"/api/library/documents/{doc1['id']}",
        headers=headers_a,
        json={"name": "Official_Sem6.pdf", "category": "Semester Mark Sheets"},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Official_Sem6.pdf"
    assert patched.json()["category"] == "Semester Mark Sheets"

    # 7. Preview & download content
    dl = client.get(
        f"/api/library/documents/{doc1['id']}/content?download=1",
        headers=headers_a,
    )
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert "attachment" in dl.headers.get("content-disposition", "")

    # 8. Owner isolation: Student B cannot see or touch Student A's docs
    b_list = client.get("/api/library/documents", headers=headers_b)
    assert b_list.status_code == 200
    assert b_list.json()["total"] == 0

    b_get = client.get(f"/api/library/documents/{doc1['id']}/content", headers=headers_b)
    assert b_get.status_code == 404

    b_del = client.delete(f"/api/library/documents/{doc1['id']}", headers=headers_b)
    assert b_del.status_code == 404

    # 9. Case integration compatibility with /api/context-war
    case_res = client.post(
        "/api/context-war",
        headers=headers_a,
        json={
            "case_id": f"CASE-LIB-{secrets.token_hex(3)}",
            "question": "Is Ananya Rao eligible for Meridian Tech?",
            "documents": [
                {
                    "id": "D1",
                    "text": "Final Placement Policy: Meridian Tech requires CGPA >= 7.0 and zero active backlogs.",
                },
                {
                    "id": doc1["doc_code"],
                    "text": doc1["extracted_text"],
                },
            ],
        },
    )
    assert case_res.status_code == 200
    assert case_res.json()["decision"] in {"eligible", "ineligible", "insufficient_info"}

    # 10. Delete documents
    del1 = client.delete(f"/api/library/documents/{doc1['id']}", headers=headers_a)
    assert del1.status_code == 200
    del2 = client.delete(f"/api/library/documents/{doc2['id']}", headers=headers_a)
    assert del2.status_code == 200
    assert client.get("/api/library/documents", headers=headers_a).json()["total"] == 0
