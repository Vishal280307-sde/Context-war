"""Comprehensive tests for Multi-Format Document Ingestion, OCR, Classification, Validation & Gemini/OpenAI Extraction."""

from __future__ import annotations

import base64
import io
import json
import secrets

import docx
import httpx
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend import extractor as ext_mod
from backend.doc_ingestion import ingest_document_bytes
from backend.main import app
from backend.schemas import ContextWarRequest, DocumentInput

client = TestClient(app)


def _make_text_pdf(pages_lines: list[list[str]], encrypt_pw: str | None = None) -> bytes:
    doc = pymupdf.open()
    for lines in pages_lines:
        page = doc.new_page(width=595, height=842)
        y = 60
        for line in lines:
            page.insert_text((50, y), line, fontsize=12)
            y += 22
    if encrypt_pw:
        return doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw=encrypt_pw,
            user_pw=encrypt_pw,
        )
    return doc.tobytes()


def _make_table_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), "Semester Mark Sheet - Academic Year: 2025-26", fontsize=13)
    page.insert_text((50, 75), "Student Name: Kavya Nair | Roll No: CS22B041", fontsize=11)
    # Draw bordered table
    x0, y0, col_w, row_h = 50, 110, 160, 28
    rows = [
        ["Subject", "Marks Obtained", "Max Marks"],
        ["Algorithms", "88", "100"],
        ["Databases", "92", "100"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            rect = pymupdf.Rect(x0 + c_idx * col_w, y0 + r_idx * row_h, x0 + (c_idx + 1) * col_w, y0 + (r_idx + 1) * row_h)
            page.draw_rect(rect, width=1)
            page.insert_text((rect.x0 + 8, rect.y0 + 18), val, fontsize=10)
    page.insert_text((50, 230), "CGPA: 8.9 | Zero active backlogs", fontsize=11)
    return doc.tobytes()


def _make_ocr_image(lines: list[str], size=(960, 420), rotate_deg: int = 0, blur_radius: float = 0.0) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 24)
    except Exception:
        font = ImageFont.load_default()
    y = 36
    for line in lines:
        draw.text((36, y), line, fill=(10, 10, 10), font=font)
        y += 44
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(lines: list[str]) -> bytes:
    png_bytes = _make_ocr_image(lines)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_image(pymupdf.Rect(20, 20, 575, 360), stream=png_bytes)
    return doc.tobytes()


def _make_docx_bytes(
    paragraphs: list[str],
    tables: list[list[list[str]]] | None = None,
    header_text: str | None = None,
    footer_text: str | None = None,
) -> bytes:
    d = docx.Document()
    if header_text:
        d.sections[0].header.paragraphs[0].text = header_text
    for p in paragraphs:
        d.add_paragraph(p)
    for tbl_data in tables or []:
        t = d.add_table(rows=len(tbl_data), cols=len(tbl_data[0]))
        for r_i, row in enumerate(tbl_data):
            for c_i, val in enumerate(row):
                t.cell(r_i, c_i).text = val
    if footer_text:
        d.sections[0].footer.paragraphs[0].text = footer_text
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_pdf_text_multipage_tables_scanned_encrypted_and_corrupted():
    # 1. Text-based multi-page PDF preserves page-level traces
    mp_pdf = _make_text_pdf([
        ["Academic Transcript", "Student Name: Aarav Mehta", "Roll No: CS22B019", "Academic Year: 2025-26"],
        ["Cumulative Summary", "CGPA: 8.6", "Zero active backlogs"],
    ])
    res = ingest_document_bytes(mp_pdf, "transcript.pdf", doc_id="D-MP", use_cache=False)
    assert res.extraction_status == "success"
    assert res.classification.predicted_category == "Academic Transcripts"
    assert res.academic_fields.student_name == "Aarav Mehta"
    assert res.academic_fields.cgpa == 8.6
    assert res.academic_fields.active_backlogs == 0
    pages_by_field = {t.field_name: t.page_number for t in res.evidence_traces}
    assert pages_by_field["student_name"] == 1
    assert pages_by_field["cgpa"] == 2

    # 2. PDF with tables
    tbl_pdf = _make_table_pdf()
    tbl_res = ingest_document_bytes(tbl_pdf, "sem_marks.pdf", doc_id="D-TBL", use_cache=False)
    assert tbl_res.pages[0].tables
    assert tbl_res.academic_fields.cgpa == 8.9

    # 3. Scanned PDF triggers local OCR
    scan_pdf = _make_scanned_pdf([
        "SEMESTER MARK SHEET",
        "Student Name: Priya Iyer",
        "Roll Number: EC22B007",
        "Academic Year: 2025-26",
        "CGPA: 7.95",
    ])
    scan_res = ingest_document_bytes(scan_pdf, "scanned_marksheet.pdf", doc_id="D-SCAN", use_cache=False)
    assert scan_res.extraction_method == "pdf_ocr"
    assert scan_res.ocr_confidence is not None and scan_res.ocr_confidence > 0.5
    assert "Priya" in scan_res.full_text or "7.95" in scan_res.full_text

    # 4. Encrypted PDF detected cleanly
    enc_pdf = _make_text_pdf([["Secret Transcript"]], encrypt_pw="topsecret")
    enc_res = ingest_document_bytes(enc_pdf, "locked.pdf", doc_id="D-ENC", use_cache=False)
    assert enc_res.extraction_status == "failed"
    assert enc_res.metadata.get("encrypted") is True

    # 5. Corrupted PDF handled gracefully
    bad_pdf = b"%PDF-1.4\ncorrupted-binary-stream-no-xref"
    bad_res = ingest_document_bytes(bad_pdf, "broken.pdf", doc_id="D-BAD", use_cache=False)
    assert bad_res.extraction_status == "failed"


def test_image_ocr_clear_blurry_rotated_lowres_and_multi_student():
    # 1. Clear marksheet PNG
    clear_img = _make_ocr_image([
        "OFFICIAL SEMESTER MARK SHEET",
        "Student Name: Rohan Kulkarni",
        "Roll No: CS22B014",
        "Academic Year: 2025-26",
        "CGPA: 8.40",
    ])
    clear_res = ingest_document_bytes(clear_img, "marksheet.png", doc_id="IMG-1", use_cache=False)
    assert clear_res.extraction_method == "image_ocr"
    assert clear_res.ocr_confidence is not None and clear_res.ocr_confidence > 0.65
    assert "Rohan" in clear_res.full_text

    # 2. Blurry certificate flagged for human review
    blurry_img = _make_ocr_image(["Certificate of Completion", "Recipient: Rohan Kulkarni"], blur_radius=6.0)
    blurry_res = ingest_document_bytes(blurry_img, "blurry.png", doc_id="IMG-BLUR", use_cache=False)
    assert blurry_res.extraction_status in ("needs_review", "failed")
    assert any("blurry" in r.lower() or "unreadable" in r.lower() for r in blurry_res.review_reasons)

    # 3. Rotated certificate auto-rotated and extracted
    rot_img = _make_ocr_image(["BONAFIDE CERTIFICATE", "Student Name: Meera Das"], rotate_deg=90)
    rot_res = ingest_document_bytes(rot_img, "rotated.png", doc_id="IMG-ROT", use_cache=False)
    assert rot_res.metadata.get("rotation_applied_deg") in (0, 90, 180, 270)
    assert rot_res.full_text.strip()

    # 4. Low-resolution image flagged
    low_img = _make_ocr_image(["CGPA: 7.2"], size=(220, 120))
    low_res = ingest_document_bytes(low_img, "tiny.png", doc_id="IMG-LOW", use_cache=False)
    assert any("low resolution" in r.lower() or "too small" in r.lower() for r in low_res.review_reasons)

    # 5. Multiple students in one document flagged
    multi_pdf = _make_text_pdf([[
        "Student Name: Asha Patel | CGPA: 7.5",
        "Student Name: Asha Verma | CGPA: 8.2",
    ]])
    multi_res = ingest_document_bytes(multi_pdf, "multi.pdf", doc_id="PDF-MULTI", use_cache=False)
    assert multi_res.validation_status == "contradictions"
    assert multi_res.extraction_status == "needs_review"


def test_docx_tables_headers_footers_and_contradiction_validation():
    # 1. DOCX policy with tables, header, footer, and amendment info
    policy_docx = _make_docx_bytes(
        paragraphs=[
            "Official Placement Policy Addendum - Effective from: 2026-01-15",
            "Amends: Policy-2025-V1",
        ],
        tables=[[
            ["Criterion", "Requirement"],
            ["Minimum CGPA", ">= 7.0"],
            ["Backlogs", "Zero active backlogs"],
        ]],
        header_text="INSTITUTIONAL PLACEMENT CELL",
        footer_text="Approved Academic Policy",
    )
    doc_res = ingest_document_bytes(policy_docx, "policy.docx", doc_id="DOCX-1", use_cache=False)
    assert doc_res.classification.predicted_category == "Policy Amendments and Corrections"
    assert doc_res.policy_fields.amendment_ref is not None
    assert "Minimum CGPA" in doc_res.full_text
    assert doc_res.pages[0].tables

    # 2. Contradictory marksheet math
    contra_pdf = _make_text_pdf([[
        "Semester Mark Sheet",
        "Student Name: Vikram Sen",
        "Academic Year: 2025-26",
        "Marks Obtained: 450/500",
        "Percentage: 62.0%",
    ]])
    contra_res = ingest_document_bytes(contra_pdf, "contra.pdf", doc_id="PDF-CON", use_cache=False)
    assert contra_res.validation_status == "contradictions"
    assert contra_res.extraction_status == "needs_review"

    # 3. Corrupted / fake DOCX signature rejected
    fake_docx = b"not-a-zip-file"
    fake_res = ingest_document_bytes(fake_docx, "bad.docx", doc_id="DOCX-BAD", use_cache=False)
    assert fake_res.extraction_status == "failed"


def test_gemini_and_openai_provider_integration_and_fallbacks(monkeypatch):
    req = ContextWarRequest(
        case_id="LLM-TEST-01",
        question="Does Asha qualify for Nexa?",
        documents=[
            DocumentInput(id="D1", text="Nexa requires CGPA >= 7.0 and zero active backlogs."),
            DocumentInput(id="D2", text="Asha has CGPA 7.4 and zero active backlogs."),
        ],
    )
    valid_llm_payload = ext_mod._deterministic_extract(req).model_dump(mode="json")

    # 1. Gemini provider invoked when GEMINI_API_KEY + CONTEXT_WAR_LLM_PROVIDER=gemini
    monkeypatch.setenv("CONTEXT_WAR_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    called_urls: list[str] = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=httpx.Request("POST", "https://example.com"), response=httpx.Response(self.status_code))

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            called_urls.append(url)
            return _FakeResp(
                200,
                {"candidates": [{"content": {"parts": [{"text": json.dumps(valid_llm_payload)}]}}]},
            )

    monkeypatch.setattr(ext_mod.httpx, "Client", _FakeClient)
    res_gem = ext_mod.extract_case(req, use_llm=True)
    assert res_gem.extraction_mode == "llm_gemini"
    assert any("generativelanguage.googleapis.com" in u for u in called_urls)
    diag = ext_mod.get_llm_provider_diagnostics()
    assert diag["active_provider"] == "gemini"
    assert diag["last_status"] == "success"

    # 2. Malformed JSON falls back honestly to deterministic_nlp
    class _BadJsonClient(_FakeClient):
        def post(self, url, **kwargs):
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "{not-json"}]}}]})

    monkeypatch.setattr(ext_mod.httpx, "Client", _BadJsonClient)
    res_bad = ext_mod.extract_case(req, use_llm=True)
    assert res_bad.extraction_mode == "deterministic_nlp"
    assert ext_mod.get_llm_provider_diagnostics()["last_status"] == "invalid_output"

    # 3. Timeout falls back honestly
    class _TimeoutClient(_FakeClient):
        def post(self, url, **kwargs):
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(ext_mod.httpx, "Client", _TimeoutClient)
    res_to = ext_mod.extract_case(req, use_llm=True)
    assert res_to.extraction_mode == "deterministic_nlp"
    assert ext_mod.get_llm_provider_diagnostics()["last_status"] == "timeout"

    # 4. Rate limit (429) falls back honestly
    class _RateLimitClient(_FakeClient):
        def post(self, url, **kwargs):
            return _FakeResp(429, {})

    monkeypatch.setattr(ext_mod.httpx, "Client", _RateLimitClient)
    res_rl = ext_mod.extract_case(req, use_llm=True)
    assert res_rl.extraction_mode == "deterministic_nlp"
    assert ext_mod.get_llm_provider_diagnostics()["last_status"] == "rate_limited"


def test_synthetic_corpus_ground_truth_benchmark_and_library_integration():
    corpus = [
        (
            "text_marksheet.pdf",
            _make_text_pdf([["Semester Mark Sheet", "Student Name: Nisha Rao", "Roll No: CS22B099", "Academic Year: 2025-26", "CGPA: 8.1"]]),
            "Semester Mark Sheets",
            "success",
        ),
        (
            "policy_table.docx",
            _make_docx_bytes(["Official Placement Policy"], tables=[[["Rule", "Value"], ["Minimum CGPA", ">= 7.0"]]]),
            "Official Academic Policies",
            "success",
        ),
        (
            "scanned_transcript.pdf",
            _make_scanned_pdf(["ACADEMIC TRANSCRIPT", "Student Name: Kabir Verma", "Academic Year: 2025-26", "CGPA: 7.6"]),
            "Academic Transcripts",
            "success",
        ),
        (
            "corrupted.pdf",
            b"%PDF-1.4\nbad",
            "Unknown / Unclassified",
            "failed",
        ),
    ]

    cls_correct = 0
    trace_present = 0
    for fname, raw, expected_cat, expected_status in corpus:
        out = ingest_document_bytes(raw, fname, doc_id=f"CORP-{fname}", use_cache=False)
        if out.classification.predicted_category == expected_cat:
            cls_correct += 1
        if expected_status == "failed":
            assert out.extraction_status == "failed"
        else:
            assert out.extraction_status in ("success", "partial", "needs_review")
            if out.evidence_traces:
                trace_present += 1

    assert cls_correct == len(corpus)
    assert trace_present == 3

    # Integration with /api/library/workspace/ingest (must require authentication)
    anon_ws = client.post(
        "/api/library/workspace/ingest",
        json={
            "doc_id": "WS-1",
            "filename": "policy_table.docx",
            "content_base64": base64.b64encode(corpus[1][1]).decode(),
        },
    )
    assert anon_ws.status_code == 401

    email = f"ws_{secrets.token_hex(4)}@example.edu"
    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "WS Student",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    client.post("/api/auth/verify-email", json={"token": reg.json()["dev_verification_token"]})
    tok = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"}).json()["access_token"]
    ws_res = client.post(
        "/api/library/workspace/ingest",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "doc_id": "WS-1",
            "filename": "policy_table.docx",
            "content_base64": base64.b64encode(corpus[1][1]).decode(),
        },
    )
    assert ws_res.status_code == 200
    assert ws_res.json()["classification"]["predicted_category"] == "Official Academic Policies"
