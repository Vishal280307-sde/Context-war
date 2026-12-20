"""Multi-format document ingestion, signature validation, classification, structured extraction & traceability."""

from __future__ import annotations

import hashlib
import io
import os
import re
import threading
import time
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import Any, Literal, Optional

import docx
import pymupdf
from pydantic import BaseModel, Field

from .ocr_engine import OCRProvider, get_ocr_provider

MAX_PDF_PAGES = int(os.getenv("CONTEXT_WAR_MAX_PDF_PAGES", "50"))
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # Zip-bomb guard (50 MB)
MAX_INGESTION_CACHE_ENTRIES = int(os.getenv("CONTEXT_WAR_INGESTION_CACHE_MAX", "128"))
INGESTION_CACHE_TTL_S = int(os.getenv("CONTEXT_WAR_INGESTION_CACHE_TTL_S", "1800"))
MAX_CONCURRENT_INGESTIONS = int(os.getenv("CONTEXT_WAR_MAX_CONCURRENT_INGESTIONS", "4"))

_INGESTION_SEMAPHORE = threading.BoundedSemaphore(max(1, MAX_CONCURRENT_INGESTIONS))

try:
    from PIL import Image as _PILImage

    _PILImage.MAX_IMAGE_PIXELS = int(os.getenv("CONTEXT_WAR_MAX_IMAGE_PIXELS", "40000000"))
except Exception:
    pass

DOCUMENT_CATEGORIES = [
    "Academic Transcripts",
    "Semester Mark Sheets",
    "Class 10 Mark Sheet",
    "Class 12 Mark Sheet",
    "Degree Certificates",
    "Bonafide Certificates",
    "Internship Certificates",
    "Course Completion Certificates",
    "Official Academic Policies",
    "Policy Amendments and Corrections",
    "Identity Documents",
    "Other Academic Documents",
]


class PageExtraction(BaseModel):
    page_number: int
    text: str = ""
    tables: list[list[list[str]]] = Field(default_factory=list)
    extraction_method: str = "unknown"  # pdf_text | pdf_ocr | pdf_mixed | image_ocr | docx | plain_text
    ocr_confidence: Optional[float] = None
    is_empty: bool = False
    warnings: list[str] = Field(default_factory=list)


class ClassificationResult(BaseModel):
    predicted_category: str = "Unknown / Unclassified"
    classification_confidence: Optional[float] = None
    rationale: str = ""
    review_required: bool = True


class EvidenceTrace(BaseModel):
    doc_id: str
    filename: str
    page_number: Optional[int] = None
    excerpt: str
    field_name: str
    field_value: Any
    extraction_method: str
    extraction_status: str
    validation_status: str


class StructuredAcademicFields(BaseModel):
    student_name: Optional[str] = None
    institution_name: Optional[str] = None
    roll_number: Optional[str] = None
    course: Optional[str] = None
    semester: Optional[str] = None
    academic_year: Optional[str] = None
    marks_obtained: Optional[float] = None
    max_marks: Optional[float] = None
    percentage: Optional[float] = None
    cgpa: Optional[float] = None
    result_status: Optional[str] = None
    active_backlogs: Optional[int] = None


class StructuredPolicyFields(BaseModel):
    issuing_institution: Optional[str] = None
    policy_title: Optional[str] = None
    policy_id: Optional[str] = None
    publication_date: Optional[str] = None
    effective_date: Optional[str] = None
    min_cgpa: Optional[float] = None
    min_percentage: Optional[float] = None
    max_backlogs: Optional[int] = None
    applicable_year: Optional[str] = None
    amendment_ref: Optional[str] = None
    supersedes_ref: Optional[str] = None


class StructuredCertificateFields(BaseModel):
    issuing_organization: Optional[str] = None
    certificate_title: Optional[str] = None
    recipient_name: Optional[str] = None
    issue_date: Optional[str] = None


class IngestedDocumentResult(BaseModel):
    doc_id: str
    filename: str
    file_type: str
    content_hash: str
    extraction_status: Literal["success", "partial", "needs_review", "failed"]
    validation_status: Literal["valid", "warnings", "contradictions", "failed"]
    extraction_method: str
    ocr_confidence: Optional[float] = None
    classification: ClassificationResult
    pages: list[PageExtraction] = Field(default_factory=list)
    full_text: str = ""
    extracted_summary_for_case: str = ""
    academic_fields: StructuredAcademicFields = Field(default_factory=StructuredAcademicFields)
    policy_fields: StructuredPolicyFields = Field(default_factory=StructuredPolicyFields)
    certificate_fields: StructuredCertificateFields = Field(default_factory=StructuredCertificateFields)
    evidence_traces: list[EvidenceTrace] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


_CACHE_LOCK = threading.Lock()
_INGESTION_CACHE: OrderedDict[str, tuple[float, IngestedDocumentResult]] = OrderedDict()


def _cache_get(key: str) -> Optional[IngestedDocumentResult]:
    now = time.time()
    with _CACHE_LOCK:
        entry = _INGESTION_CACHE.get(key)
        if not entry:
            return None
        ts, value = entry
        if now - ts > INGESTION_CACHE_TTL_S:
            _INGESTION_CACHE.pop(key, None)
            return None
        _INGESTION_CACHE.move_to_end(key)
        return value


def _cache_set(key: str, value: IngestedDocumentResult) -> None:
    if MAX_INGESTION_CACHE_ENTRIES <= 0:
        return
    now = time.time()
    with _CACHE_LOCK:
        _INGESTION_CACHE[key] = (now, value)
        _INGESTION_CACHE.move_to_end(key)
        while len(_INGESTION_CACHE) > MAX_INGESTION_CACHE_ENTRIES:
            _INGESTION_CACHE.popitem(last=False)


def get_ingestion_cache_stats() -> dict[str, int]:
    """Return safe internal cache diagnostics without exposing document contents."""
    with _CACHE_LOCK:
        return {
            "entries": len(_INGESTION_CACHE),
            "max_entries": MAX_INGESTION_CACHE_ENTRIES,
            "ttl_seconds": INGESTION_CACHE_TTL_S,
        }


def validate_file_signature(raw_bytes: bytes, filename: str) -> tuple[bool, str]:
    """Verify actual magic-byte file signature and safe archive structure."""
    ext = Path(filename).suffix.lower()
    if not raw_bytes:
        return False, "File is empty."

    if ext == ".pdf":
        if not raw_bytes.lstrip()[:8].startswith(b"%PDF-"):
            return False, "File signature does not match a valid PDF document."
        return True, "PDF"

    if ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            return False, "File signature does not match PNG format."
        return True, "PNG"

    if ext in {".jpg", ".jpeg"}:
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            return False, "File signature does not match JPEG format."
        return True, "JPG"

    if ext == ".docx":
        if not raw_bytes.startswith(b"PK\x03\x04"):
            return False, "File signature does not match DOCX (ZIP) format."
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                total_uncompressed = 0
                has_doc_xml = False
                for info in zf.infolist():
                    if ".." in Path(info.filename).parts or info.filename.startswith(("/", "\\")):
                        return False, "Unsafe path entry detected inside DOCX archive."
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                        return False, "DOCX archive exceeds safe uncompressed size limit."
                    if info.filename == "word/document.xml":
                        has_doc_xml = True
                if not has_doc_xml:
                    return False, "Invalid DOCX structure (missing word/document.xml)."
        except zipfile.BadZipFile:
            return False, "Corrupted DOCX archive."
        return True, "DOCX"

    if ext == ".doc":
        if not raw_bytes.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            return False, "File signature does not match legacy DOC format."
        return True, "DOC"

    return False, f"Unsupported file extension '{ext}'."


def _format_table_lines(table_rows: list[list[str]]) -> str:
    lines: list[str] = []
    for row in table_rows:
        cleaned = [str(c or "").replace("\n", " ").strip() for c in row]
        if any(cleaned):
            lines.append(" | ".join(cleaned))
    return "\n".join(lines)


def _extract_pdf(
    raw_bytes: bytes, ocr_provider: OCRProvider
) -> tuple[list[PageExtraction], list[str], list[str], dict[str, Any]]:
    """Extract text, tables, and OCR fallback from PDFs while preserving page numbers."""
    pages: list[PageExtraction] = []
    review_reasons: list[str] = []
    errors: list[str] = []
    meta: dict[str, Any] = {}

    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception as exc:
        return [], [], [f"Corrupted or unreadable PDF: {exc}"], meta

    try:
        if doc.is_encrypted or getattr(doc, "needs_pass", False):
            return [], [], ["Encrypted or password-protected PDF cannot be read."], {"encrypted": True}

        total_pages = len(doc)
        meta["page_count"] = total_pages
        if total_pages == 0:
            return [], [], ["PDF contains 0 pages."], meta

        if total_pages > MAX_PDF_PAGES:
            review_reasons.append(
                f"PDF has {total_pages} pages; truncated at configured limit of {MAX_PDF_PAGES} pages."
            )

        for idx in range(min(total_pages, MAX_PDF_PAGES)):
            page_num = idx + 1
            page = doc[idx]
            raw_text = (page.get_text("text") or "").strip()

            extracted_tables: list[list[list[str]]] = []
            try:
                tf = page.find_tables()
                for tbl in getattr(tf, "tables", []):
                    rows = tbl.extract()
                    if rows:
                        extracted_tables.append(
                            [[str(cell or "").strip() for cell in row] for row in rows]
                        )
            except Exception:
                pass

            table_text = "\n".join(_format_table_lines(t) for t in extracted_tables if t).strip()
            combined_text = raw_text
            if table_text and table_text not in raw_text:
                combined_text = f"{raw_text}\n{table_text}".strip() if raw_text else table_text

            non_ws_len = len(re.sub(r"\s+", "", combined_text))
            page_warnings: list[str] = []
            method = "pdf_text"
            ocr_conf: Optional[float] = None

            # Trigger OCR when embedded text is absent or minimal (< 25 non-whitespace chars)
            if non_ws_len < 25:
                pix = page.get_pixmap(dpi=200)
                ocr_res = ocr_provider.extract_text(pix.tobytes("png"))
                ocr_conf = ocr_res.confidence
                page_warnings.extend(ocr_res.warnings)
                if ocr_res.text.strip():
                    if non_ws_len > 0:
                        combined_text = f"{combined_text}\n{ocr_res.text}".strip()
                        method = "pdf_mixed"
                    else:
                        combined_text = ocr_res.text.strip()
                        method = "pdf_ocr"
                else:
                    method = "pdf_ocr"

            is_empty = not bool(combined_text.strip())
            if is_empty:
                page_warnings.append(f"Page {page_num} is empty or unreadable.")
                review_reasons.append(f"Page {page_num} has no readable text.")

            if page_warnings:
                for w in page_warnings:
                    if w not in review_reasons:
                        review_reasons.append(w)

            pages.append(
                PageExtraction(
                    page_number=page_num,
                    text=combined_text,
                    tables=extracted_tables,
                    extraction_method=method,
                    ocr_confidence=ocr_conf,
                    is_empty=is_empty,
                    warnings=page_warnings,
                )
            )
    finally:
        doc.close()

    return pages, review_reasons, errors, meta


def _extract_docx(raw_bytes: bytes) -> tuple[list[PageExtraction], list[str], list[str], dict[str, Any]]:
    """Extract paragraphs, tables (with headers), headers/footers, and metadata from DOCX."""
    try:
        document = docx.Document(io.BytesIO(raw_bytes))
    except Exception as exc:
        return [], [], [f"Corrupted or unreadable DOCX: {exc}"], {}

    meta: dict[str, Any] = {}
    try:
        cp = document.core_properties
        if cp.title:
            meta["title"] = cp.title
        if cp.author:
            meta["author"] = cp.author
    except Exception:
        pass

    parts: list[str] = []
    # Headers & footers
    for sec in document.sections:
        for p in sec.header.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())

    # Preserve logical document order of paragraphs and tables
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    tables_out: list[list[list[str]]] = []
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            txt = Paragraph(child, document).text.strip()
            if txt:
                parts.append(txt)
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, document)
            rows = [[cell.text.replace("\n", " ").strip() for cell in row.cells] for row in tbl.rows]
            if rows:
                tables_out.append(rows)
                formatted = _format_table_lines(rows)
                if formatted:
                    parts.append(formatted)

    for sec in document.sections:
        for p in sec.footer.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())

    full_text = "\n".join(parts).strip()
    is_empty = not bool(full_text)
    review_reasons = ["DOCX document contains no readable text."] if is_empty else []

    return (
        [
            PageExtraction(
                page_number=1,
                text=full_text,
                tables=tables_out,
                extraction_method="docx",
                is_empty=is_empty,
                warnings=review_reasons,
            )
        ],
        review_reasons,
        [],
        meta,
    )


def _extract_image(
    raw_bytes: bytes, ocr_provider: OCRProvider
) -> tuple[list[PageExtraction], list[str], list[str], dict[str, Any]]:
    ocr_res = ocr_provider.extract_text(raw_bytes)
    is_empty = not bool(ocr_res.text.strip())
    errors = list(ocr_res.warnings) if (is_empty and ocr_res.quality_status == "unreadable") else []
    review_reasons = list(ocr_res.warnings)
    return (
        [
            PageExtraction(
                page_number=1,
                text=ocr_res.text,
                extraction_method="image_ocr",
                ocr_confidence=ocr_res.confidence,
                is_empty=is_empty,
                warnings=ocr_res.warnings,
            )
        ],
        review_reasons,
        errors,
        {
            "ocr_quality_status": ocr_res.quality_status,
            "rotation_applied_deg": ocr_res.rotation_applied_deg,
            "ocr_provider": ocr_res.provider_name,
        },
    )


def classify_document_content(text: str, metadata: dict[str, Any] | None = None) -> ClassificationResult:
    """Classify document purely from extracted content & metadata (never filename alone)."""
    combined = f"{(metadata or {}).get('title', '')}\n{text}".lower()
    if len(re.sub(r"\s+", "", combined)) < 15:
        return ClassificationResult(
            predicted_category="Unknown / Unclassified",
            classification_confidence=None,
            rationale="Insufficient extracted text to classify document reliably.",
            review_required=True,
        )

    rules: list[tuple[str, list[str]]] = [
        ("Policy Amendments and Corrections", ["addendum", "amendment", "amends", "amending", "corrigendum", "supersedes", "superseding", "revised policy", "official correction"]),
        ("Official Academic Policies", ["placement policy", "eligibility criteria", "eligibility policy", "minimum cgpa", "zero active backlogs", "policy"]),
        ("Class 10 Mark Sheet", ["class x", "class 10", "10th", "secondary school", "ssc", "matriculation"]),
        ("Class 12 Mark Sheet", ["class xii", "class 12", "12th", "senior secondary", "hsc", "intermediate"]),
        ("Semester Mark Sheets", ["semester", "sem ", "sgpa", "grade sheet", "statement of marks", "marksheet", "mark sheet"]),
        ("Academic Transcripts", ["transcript", "cumulative grade", "cgpa", "consolidated marks"]),
        ("Degree Certificates", ["degree certificate", "bachelor of", "master of", "conferred the degree", "provisional degree"]),
        ("Bonafide Certificates", ["bonafide", "bona fide", "regular student of this institution"]),
        ("Internship Certificates", ["internship", "intern", "summer training", "industrial training"]),
        ("Course Completion Certificates", ["course completion", "successfully completed the course", "certificate of completion"]),
        ("Identity Documents", ["identity card", "student id", "aadhaar", "passport", "pan card", "date of birth"]),
    ]

    scores: list[tuple[str, int, list[str]]] = []
    for cat, kws in rules:
        hits = [kw for kw in kws if kw in combined]
        if hits:
            scores.append((cat, len(hits), hits))

    if not scores:
        return ClassificationResult(
            predicted_category="Unknown / Unclassified",
            classification_confidence=None,
            rationale="No recognized academic category markers found in document text.",
            review_required=True,
        )

    scores.sort(key=lambda x: x[1], reverse=True)
    # Explicit amendment/addendum markers take precedence over generic policy terms
    amend_entry = next((s for s in scores if s[0] == "Policy Amendments and Corrections"), None)
    if amend_entry and any(k in amend_entry[2] for k in ("addendum", "amendment", "amends", "corrigendum", "supersedes")):
        top_cat, top_hits, hit_words = amend_entry
    else:
        top_cat, top_hits, hit_words = scores[0]
    ambiguous = len(scores) > 1 and scores[1][1] == top_hits
    conf = round(min(0.95, 0.45 + 0.15 * top_hits), 2)
    return ClassificationResult(
        predicted_category=top_cat,
        classification_confidence=conf,
        rationale=f"Matched content signals: {', '.join(hit_words[:4])}.",
        review_required=ambiguous or top_hits == 1,
    )


def _extract_and_validate_structured(
    doc_id: str,
    filename: str,
    pages: list[PageExtraction],
    full_text: str,
    classification: ClassificationResult,
    extraction_method: str,
) -> tuple[
    StructuredAcademicFields,
    StructuredPolicyFields,
    StructuredCertificateFields,
    list[EvidenceTrace],
    Literal["valid", "warnings", "contradictions", "failed"],
    list[str],
]:
    acad = StructuredAcademicFields()
    pol = StructuredPolicyFields()
    cert = StructuredCertificateFields()
    traces: list[EvidenceTrace] = []
    review_reasons: list[str] = []
    val_status: Literal["valid", "warnings", "contradictions", "failed"] = "valid"

    def find_page_and_excerpt(pattern_match: re.Match[str]) -> tuple[Optional[int], str]:
        snippet = pattern_match.group(0).strip()
        for p in pages:
            if snippet.lower() in p.text.lower():
                idx = p.text.lower().find(snippet.lower())
                start = max(0, idx - 30)
                end = min(len(p.text), idx + len(snippet) + 40)
                return p.page_number, p.text[start:end].replace("\n", " ").strip()
        return (pages[0].page_number if pages else None), snippet

    def add_trace(field: str, value: Any, m: Optional[re.Match[str]], status: str = "valid") -> None:
        pg, ex = find_page_and_excerpt(m) if m else (pages[0].page_number if pages else None, full_text[:120])
        traces.append(
            EvidenceTrace(
                doc_id=doc_id,
                filename=filename,
                page_number=pg,
                excerpt=ex,
                field_name=field,
                field_value=value,
                extraction_method=extraction_method,
                extraction_status="extracted",
                validation_status=status,
            )
        )

    # 1. Student / Recipient / Roll / Academic Year
    name_matches = re.findall(
        r"(?:Student\s*Name|Candidate\s*Name|Name\s*of\s*Student|Recipient|Awarded\s*to)\s*[:\-]\s*([A-Z][A-Za-z .]{2,50})",
        full_text,
    )
    unique_names = list(dict.fromkeys(n.strip() for n in name_matches if n.strip()))
    if len(unique_names) > 1:
        val_status = "contradictions"
        review_reasons.append(f"Multiple student names detected in one document: {', '.join(unique_names[:3])}.")
    if unique_names:
        acad.student_name = unique_names[0]
        cert.recipient_name = unique_names[0]
        m_name = re.search(
            r"(?:Student\s*Name|Candidate\s*Name|Name\s*of\s*Student|Recipient|Awarded\s*to)\s*[:\-]\s*[A-Z][A-Za-z .]{2,50}",
            full_text,
        )
        add_trace("student_name", acad.student_name, m_name)

    roll_m = re.search(
        r"(?:Roll\s*(?:No\.?|Number)|Registration\s*(?:No\.?|ID))\s*[:\-#]*\s*([A-Z0-9-]{4,20})",
        full_text,
        re.IGNORECASE,
    )
    if roll_m:
        acad.roll_number = roll_m.group(1).strip().upper()
        add_trace("roll_number", acad.roll_number, roll_m)

    year_m = re.search(r"(?:Academic\s*Year|Session|Year)\s*[:\-]\s*(20\d{2}(?:\s*[-–]\s*\d{2,4})?)", full_text, re.IGNORECASE)
    if year_m:
        acad.academic_year = year_m.group(1).strip()
        pol.applicable_year = acad.academic_year
        add_trace("academic_year", acad.academic_year, year_m)

    sem_m = re.search(r"\b(?:Semester|Sem)\s*[:\-]?\s*(\d{1,2}|[IVX]{1,4})\b", full_text, re.IGNORECASE)
    if sem_m:
        acad.semester = sem_m.group(1).strip()
        add_trace("semester", acad.semester, sem_m)

    # 2. CGPA & Contradiction Detection
    cgpa_matches = list(re.finditer(r"\b(?:CGPA|Cumulative\s*GPA)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\b", full_text, re.IGNORECASE))
    if cgpa_matches and classification.predicted_category not in ("Official Academic Policies", "Policy Amendments and Corrections"):
        cgpa_vals = [float(m.group(1)) for m in cgpa_matches]
        if len(set(cgpa_vals)) > 1:
            val_status = "contradictions"
            review_reasons.append(f"Conflicting CGPA values found in document: {sorted(set(cgpa_vals))}.")
        acad.cgpa = cgpa_vals[0]
        if acad.cgpa > 10.0:
            val_status = "contradictions"
            review_reasons.append(f"CGPA value {acad.cgpa} exceeds 10.0 scale.")
        add_trace("cgpa", acad.cgpa, cgpa_matches[0], status=val_status)

    # 3. Marks Obtained / Max Marks & Percentage Math Cross-Check
    marks_m = re.search(
        r"(?:Marks\s*Obtained|Total\s*Marks)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:/|out\s*of)\s*(\d+(?:\.\d+)?)",
        full_text,
        re.IGNORECASE,
    )
    if marks_m:
        obt = float(marks_m.group(1))
        mx = float(marks_m.group(2))
        acad.marks_obtained = obt
        acad.max_marks = mx
        if mx <= 0 or obt > mx:
            val_status = "contradictions"
            review_reasons.append(f"Marks obtained ({obt}) exceed maximum marks ({mx}).")
        add_trace("marks", f"{obt}/{mx}", marks_m, status=val_status)

    pct_matches = list(re.finditer(r"(?:Percentage|Aggregate|%)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%", full_text, re.IGNORECASE))
    if pct_matches:
        pct_vals = [float(m.group(1)) for m in pct_matches]
        if len(set(pct_vals)) > 1:
            val_status = "contradictions"
            review_reasons.append(f"Conflicting percentage values found: {sorted(set(pct_vals))}.")
        acad.percentage = pct_vals[0]
        if acad.marks_obtained is not None and acad.max_marks and acad.max_marks > 0:
            expected_pct = (acad.marks_obtained / acad.max_marks) * 100.0
            if abs(expected_pct - acad.percentage) > 1.5:
                val_status = "contradictions"
                review_reasons.append(
                    f"Stated percentage ({acad.percentage}%) contradicts marks ({acad.marks_obtained}/{acad.max_marks} = {expected_pct:.1f}%)."
                )
        add_trace("percentage", acad.percentage, pct_matches[0], status=val_status)

    # 4. Backlogs
    if re.search(r"\b(?:zero|0|no)\s+(?:active\s+)?backlogs?\b", full_text, re.IGNORECASE):
        acad.active_backlogs = 0
        m_b = re.search(r"\b(?:zero|0|no)\s+(?:active\s+)?backlogs?\b", full_text, re.IGNORECASE)
        add_trace("active_backlogs", 0, m_b)
    else:
        bm = re.search(r"(?:active\s*)?backlogs?\s*[:=\-]?\s*(\d+)\b", full_text, re.IGNORECASE)
        if bm and classification.predicted_category not in ("Official Academic Policies", "Policy Amendments and Corrections"):
            acad.active_backlogs = int(bm.group(1))
            add_trace("active_backlogs", acad.active_backlogs, bm)

    # 5. Policy Fields
    if classification.predicted_category in ("Official Academic Policies", "Policy Amendments and Corrections") or re.search(
        r"\b(?:minimum\s+cgpa|eligibility|addendum|amendment|supersedes)\b", full_text, re.IGNORECASE
    ):
        min_cgpa_m = re.search(
            r"(?:minimum\s+cgpa(?:\s*[:\|\-]\s*(?:>=|at\s+least)?)?|cgpa\s*(?:>=|at\s+least))\s*[:\-]?\s*(\d+(?:\.\d+)?)",
            full_text,
            re.IGNORECASE,
        )
        if min_cgpa_m:
            pol.min_cgpa = float(min_cgpa_m.group(1))
            add_trace("min_cgpa", pol.min_cgpa, min_cgpa_m)
        min_pct_m = re.search(
            r"(?:minimum\s+percentage(?:\s*[:\|\-]\s*(?:>=|at\s+least)?)?|percentage\s*(?:>=|at\s+least))\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%?",
            full_text,
            re.IGNORECASE,
        )
        if min_pct_m:
            pol.min_percentage = float(min_pct_m.group(1))
            add_trace("min_percentage", pol.min_percentage, min_pct_m)
        eff_m = re.search(r"(?:effective\s*(?:from|date))\s*[:\-]\s*([A-Za-z0-9 ,\-]{4,30})", full_text, re.IGNORECASE)
        if eff_m:
            pol.effective_date = eff_m.group(1).strip()
            add_trace("effective_date", pol.effective_date, eff_m)
        am_m = re.search(r"(?:amends|amendment\s*(?:to|ref)|supersedes)\s*[:\-]?\s*([A-Za-z0-9_\- ]{3,40})", full_text, re.IGNORECASE)
        if am_m:
            pol.amendment_ref = am_m.group(1).strip()
            add_trace("amendment_ref", pol.amendment_ref, am_m)

    # Missing critical info checks for marksheets
    if classification.predicted_category in ("Semester Mark Sheets", "Class 10 Mark Sheet", "Class 12 Mark Sheet", "Academic Transcripts"):
        if not acad.academic_year:
            if val_status == "valid":
                val_status = "warnings"
            review_reasons.append("Academic year missing from marksheet/transcript.")

    return acad, pol, cert, traces, val_status, review_reasons


def ingest_document_bytes(
    raw_bytes: bytes,
    filename: str,
    doc_id: str = "DOC-1",
    ocr_provider: Optional[OCRProvider] = None,
    use_cache: bool = True,
) -> IngestedDocumentResult:
    """Ingest PDF, DOCX, PNG, JPG, or DOC bytes into validated structured evidence."""
    content_hash = hashlib.sha256(raw_bytes).hexdigest()
    cache_key = f"{content_hash}:{doc_id}:{filename}"
    if use_cache:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    ok, sig_or_err = validate_file_signature(raw_bytes, filename)
    if not ok:
        return IngestedDocumentResult(
            doc_id=doc_id,
            filename=filename,
            file_type=Path(filename).suffix.upper().lstrip(".") or "UNKNOWN",
            content_hash=content_hash,
            extraction_status="failed",
            validation_status="failed",
            extraction_method="none",
            classification=ClassificationResult(review_required=True),
            review_reasons=[sig_or_err],
            errors=[sig_or_err],
        )

    file_type = sig_or_err
    ocr = ocr_provider or get_ocr_provider()

    if file_type == "PDF":
        pages, review_reasons, errors, meta = _extract_pdf(raw_bytes, ocr)
    elif file_type == "DOCX":
        pages, review_reasons, errors, meta = _extract_docx(raw_bytes)
    elif file_type in {"PNG", "JPG"}:
        pages, review_reasons, errors, meta = _extract_image(raw_bytes, ocr)
    else:
        # Legacy binary .doc has no pure-Python parser; return honest partial/failed notice
        return IngestedDocumentResult(
            doc_id=doc_id,
            filename=filename,
            file_type=file_type,
            content_hash=content_hash,
            extraction_status="needs_review",
            validation_status="warnings",
            extraction_method="legacy_doc_metadata",
            classification=ClassificationResult(
                predicted_category="Other Academic Documents",
                rationale="Legacy .doc binary format requires manual verification or DOCX/PDF conversion.",
                review_required=True,
            ),
            review_reasons=["Legacy .doc format cannot be parsed reliably without DOCX/PDF conversion."],
        )

    if errors and not any(p.text.strip() for p in pages):
        return IngestedDocumentResult(
            doc_id=doc_id,
            filename=filename,
            file_type=file_type,
            content_hash=content_hash,
            extraction_status="failed",
            validation_status="failed",
            extraction_method=pages[0].extraction_method if pages else "none",
            pages=pages,
            classification=ClassificationResult(review_required=True),
            review_reasons=review_reasons or errors,
            errors=errors,
            metadata=meta,
        )

    full_text = "\n\n".join(
        f"[Page {p.page_number}] {p.text}" if len(pages) > 1 else p.text
        for p in pages
        if p.text.strip()
    ).strip()

    ocr_confs = [p.ocr_confidence for p in pages if p.ocr_confidence is not None]
    mean_ocr_conf = round(sum(ocr_confs) / len(ocr_confs), 4) if ocr_confs else None
    methods = {p.extraction_method for p in pages}
    overall_method = "pdf_mixed" if len(methods) > 1 else (next(iter(methods)) if methods else "unknown")

    classification = classify_document_content(full_text, metadata=meta)
    acad, pol, cert, traces, val_status, val_reasons = _extract_and_validate_structured(
        doc_id=doc_id,
        filename=filename,
        pages=pages,
        full_text=full_text,
        classification=classification,
        extraction_method=overall_method,
    )

    all_review = list(dict.fromkeys([*review_reasons, *val_reasons]))
    if val_status == "contradictions" or classification.review_required or any(
        "blurry" in r.lower() or "low ocr" in r.lower() or "low resolution" in r.lower()
        for r in all_review
    ):
        ext_status: Literal["success", "partial", "needs_review", "failed"] = "needs_review"
    elif all_review or any(p.is_empty for p in pages):
        ext_status = "partial"
    else:
        ext_status = "success"

    summary_text = full_text[:3000] if full_text else f"Uploaded {file_type} document: {filename}"
    result = IngestedDocumentResult(
        doc_id=doc_id,
        filename=filename,
        file_type=file_type,
        content_hash=content_hash,
        extraction_status=ext_status,
        validation_status=val_status,
        extraction_method=overall_method,
        ocr_confidence=mean_ocr_conf,
        classification=classification,
        pages=pages,
        full_text=full_text,
        extracted_summary_for_case=summary_text,
        academic_fields=acad,
        policy_fields=pol,
        certificate_fields=cert,
        evidence_traces=traces,
        review_reasons=all_review,
        errors=errors,
        metadata=meta,
    )
    if use_cache and result.extraction_status not in {"failed", "timeout"}:
        _cache_set(cache_key, result)
    return result
