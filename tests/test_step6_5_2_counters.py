"""Step 6.5.2 automated tests: real operational counter wiring across OCR, LLM & backups."""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest

import backend.extractor as ext_mod
import backend.observability as obs
from backend.backup_restore import create_backup
from backend.coordinated_backup import create_coordinated_backup
from backend.db import reset_init_cache
from backend.ocr_engine import OCRProvider, OCRResult, extract_text_with_timeout
from backend.schemas import ContextWarRequest, DocumentInput


def _reset_op_counters() -> None:
    with obs._METRICS_LOCK:
        for k in obs._OP_COUNTERS:
            obs._OP_COUNTERS[k] = 0


def _get_op_counters() -> dict[str, int]:
    with obs._METRICS_LOCK:
        return dict(obs._OP_COUNTERS)


class _OkOCR(OCRProvider):
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        return OCRResult(text="hello", confidence=0.95, line_count=1)


class _SlowOCR(OCRProvider):
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        time.sleep(0.5)
        return OCRResult(text="late", confidence=0.9, line_count=1)


class _BoomOCR(OCRProvider):
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        raise RuntimeError("ocr crash")


def test_ocr_counters_increment_once_per_outcome() -> None:
    _reset_op_counters()
    assert extract_text_with_timeout(_OkOCR(), b"x", timeout_s=1.0).quality_status == "good"
    assert extract_text_with_timeout(_SlowOCR(), b"x", timeout_s=0.1).quality_status == "timeout"
    assert extract_text_with_timeout(_BoomOCR(), b"x", timeout_s=1.0).quality_status == "error"

    c = _get_op_counters()
    assert c["ocr_success"] == 1
    assert c["ocr_timeout"] == 1
    assert c["ocr_error"] == 1


def test_llm_error_and_deterministic_fallback_counters(monkeypatch) -> None:
    _reset_op_counters()
    req = ContextWarRequest(
        case_id="CNT-1",
        question="Is Asha eligible?",
        documents=[DocumentInput(id="D1", text="Final placement policy: minimum CGPA is 7.0.")],
    )
    # Deterministic config -> counts fallback, not llm_success or llm_error
    monkeypatch.setenv("CONTEXT_WAR_LLM_PROVIDER", "deterministic")
    res = ext_mod.extract_case(req, use_llm=True)
    assert res.case_id == "CNT-1"
    c = _get_op_counters()
    assert c["llm_success"] == 0
    assert c["llm_error"] == 0
    assert c["llm_fallback"] == 1

    # Simulated LLM timeout -> counts llm_error once + llm_fallback once
    _reset_op_counters()
    monkeypatch.setenv("CONTEXT_WAR_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

    def _timeout(*_args, **_kwargs):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(ext_mod, "_call_gemini_extract", _timeout)
    ext_mod.extract_case(req, use_llm=True)
    c2 = _get_op_counters()
    assert c2["llm_success"] == 0
    assert c2["llm_error"] == 1
    assert c2["llm_fallback"] == 1


def test_backup_and_coordinated_backup_counters(tmp_path: Path, monkeypatch) -> None:
    _reset_op_counters()
    src_db = tmp_path / "cnt.db"
    bk_dir = tmp_path / "bks"
    lib_dir = tmp_path / "lib"
    lib_dir.mkdir()
    reset_init_cache(src_db)

    res1 = create_backup(source_db=src_db, backup_dir=bk_dir)
    assert res1["status"] == "ok"
    res2 = create_coordinated_backup(source_db=src_db, library_dir=lib_dir, backup_dir=bk_dir)
    assert res2["status"] == "ok"
    assert _get_op_counters()["backup_success"] == 2
    assert _get_op_counters()["backup_failure"] == 0

    # Simulate backup failure -> increments backup_failure exactly once
    def _bad_verify(_path: Path):
        return False, "corrupt"

    import backend.backup_restore as br_mod

    monkeypatch.setattr(br_mod, "verify_sqlite_integrity", _bad_verify)
    with pytest.raises(RuntimeError, match="integrity check"):
        create_backup(source_db=src_db, backup_dir=bk_dir)
    assert _get_op_counters()["backup_failure"] == 1


def test_counter_failure_never_breaks_core_operation(monkeypatch) -> None:
    def _boom_counter(_name: str) -> None:
        raise RuntimeError("counter boom")

    monkeypatch.setattr(obs, "record_op_counter", _boom_counter)
    assert extract_text_with_timeout(_OkOCR(), b"x", timeout_s=1.0).quality_status == "good"
