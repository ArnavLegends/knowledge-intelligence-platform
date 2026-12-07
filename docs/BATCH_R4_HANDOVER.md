# Batch R4 Handover — KIP v2.0.0

**Branch:** `release/kip-v2.0`
**Date:** 2026-12-07

---

## 1. Confirmed Defects Remediated
1. **XLSX (and CSV/TSV/PPTX/JSON) Upload HTTP 400 (`backend/app/services/documents/parsers/`):**
   - **Root Cause:** `DocumentIngestionService.ingest()` calls `parser.parse(filename, content)`, whereas the 4 new parsers (`CsvTsvParser`, `XlsxParser`, `PptxParser`, `JsonParser`) had `def parse(self, raw_bytes: bytes, filename: str)` (swapped arguments), causing `openpyxl` to receive `str` instead of `bytes`.
   - **Fix:** Corrected `parse(self, filename: str, content: bytes)` across all 4 parsers and updated `tests/test_batch_c_plus_p0.py`. Verified live `POST /api/v1/documents` with `quarterly.xlsx` returns **HTTP 200 OK** (`chunks_indexed=1`).
2. **Markdown Rendering (`frontend-web/`):**
   - Installed `react-markdown` and `remark-gfm` and integrated into `ResponseBlockRenderer.tsx` and Knowledge Chat in `App.tsx` so raw `**` / `*` markers render cleanly.
3. **Functional Data Intelligence (`frontend-web/src/app/App.tsx`):**
   - Replaced placeholder text in the Data Intelligence tab with a dataset selector (`.csv`, `.tsv`, `.xlsx`), natural-language analytical input, `kipApi.runAgent` execution, and `ResponseBlockRenderer` output.

## 2. Verification Results
- **Frontend Build (`npm run build`):** `tsc -b && vite build` passed.
- **Ruff:** `ruff check backend tests evaluation scripts` & `ruff format --check backend tests evaluation scripts` passed.
- **Historical Benchmark Auditor:** `evaluation/validate_benchmark_metrics.py` passed (7/7 artifacts, 0 discrepancies).
- **Full Pytest Suite:** `477 passed, 3 warnings`.
