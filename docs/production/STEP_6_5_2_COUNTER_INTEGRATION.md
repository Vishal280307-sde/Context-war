# Context War — Step 6.5.2 Operational Counter Integration

**Branch:** `feature/step-5a-integration-hardening`  
**Starting Commit:** `1da9e3f`  
**Full Regression Suite:** `pytest -p no:cacheprovider -q tests` → **`277 passed, 0 failed, 0 skipped, 1 warning in 36.90s`**

---

## Instrumented Execution Paths
All call sites use a local `_safe_op_counter()` wrapper invoking `backend.observability.record_op_counter()` inside `try/except Exception: pass` so monitoring failures can never interrupt core operations:

1. **OCR (`backend/ocr_engine.py` → `extract_text_with_timeout`)**:
   - `ocr_success`: incremented once on non-error/non-timeout completion.
   - `ocr_timeout`: incremented once on semaphore queue timeout or processing timeout.
   - `ocr_error`: incremented once on unexpected OCR exception.
2. **LLM Extraction (`backend/extractor.py` → `_try_llm_extract`, `extract_case`)**:
   - `llm_success`: incremented once on schema-validated LLM response.
   - `llm_error`: incremented once on timeout, HTTP error (including 429), invalid JSON, or unexpected error.
   - `llm_fallback`: incremented once whenever `extract_case()` falls back to `_deterministic_extract()`. Never counted as `llm_success`.
3. **Backup (`backend/backup_restore.py` → `create_backup`, `backend/coordinated_backup.py` → `create_coordinated_backup`)**:
   - `backup_success`: incremented once after `PRAGMA integrity_check == "ok"` passes.
   - `backup_failure`: incremented once on exception or failed integrity check (no double-counting).

## Verification
- New test file: `tests/test_step6_5_2_counters.py` (4 tests verifying OCR outcomes, LLM timeout + fallback separation, backup/coordinated backup success & integrity-failure counting, and counter-exception isolation).
- Full suite: **`277 passed, 0 failed, 0 skipped, 1 warning in 36.90s`**.
- **Preservation:** `evaluator.py`, `resolver.py`, `optimizer.py`, `proof_validator.py`, `db.py`, benchmark ground truth, DB schema, API contracts, and frontend untouched.
- **Step 6.6 has not been started.**
