# INFRASCAPE Milestone 2 — Defect Resolution & Acceptance Verification

This document records the resolution and live verification of the two defects identified during the Milestone 2 acceptance test.

---

## 1. Defects Fixed

### Bug 1 — Legacy arXiv Identifier Parsing (`backend/infrascape/providers/openalex.py`)
- **Root Cause**: The previous arXiv URL regex (`arxiv\.org/abs/([^\s/?#]+)`) stopped at the first slash, truncating legacy arXiv identifiers such as `https://arxiv.org/abs/hep-ph/0208209` to `hep-ph`. Multiple distinct OpenAlex `hep-ph/*` records therefore collapsed onto a single false canonical key (`arxiv:hep-ph`).
- **Fix**: Added `extract_arxiv_id_from_url(url)` in `backend/infrascape/providers/openalex.py` with URL decoding (`unquote()`), support for `/abs/` and `/pdf/` URL variants, `.pdf` and trailing `/` stripping, full legacy (`<archive>(.<subject>)?/\d{7}`) and modern (`\d{4}\.\d{4,5}`) validation, optional `vN` version extraction, and rejection of malformed/truncated paths (e.g., `/abs/hep-ph`). Checked both `landing_page_url` and `pdf_url` in `parse_openalex_work`.
- **Regression Tests**:
  - `test_openalex_extract_arxiv_id_variants` (12 parametrized cases covering legacy IDs, `math.GT/0309123`, `%2F` URL encoding, `.pdf` URLs, version suffixes, modern IDs, and malformed/non-arXiv URLs).
  - `test_distinct_legacy_hep_ph_openalex_records_are_not_merged`.

### Bug 2 — INSPIRE Experiment Profile Lookup (`backend/infrascape/providers/inspire.py`, `backend/infrascape/services/literature.py`)
- **Root Cause**:
  1. Querying `legacy_name:ATLAS` on `https://inspirehep.net/api/experiments` returned 0 hits because INSPIRE stores `legacy_name="CERN-LHC-ATLAS"` while short name `ATLAS` sits under `experiment.short_name`. Querying `experiment.short_name:ATLAS` resolves directly to INSPIRE record `1108541`.
  2. Live INSPIRE `/experiments` responses return `description` and `long_name` as plain strings (with `long_name` sometimes wrapped as `"{ATLAS}"`) rather than lists of dicts, raising an `AttributeError` inside `asyncio.gather(..., return_exceptions=True)` in `get_collaboration()`.
- **Fix**:
  - Updated `get_experiment()`, `_pick_best_experiment_hit()`, and `_parse_experiment_hit()` in `backend/infrascape/providers/inspire.py` to try `experiment.short_name:{name}` -> `legacy_name:{name}` -> `{name}`, select the best exact match, parse string or list `description`/`long_name` values cleanly, and degrade gracefully when optional fields are absent.
  - Updated `get_collaboration()` in `backend/infrascape/services/literature.py` to log `ProviderError` warnings and re-raise unexpected non-`ProviderError` exceptions.
- **Regression Tests**:
  - Updated `INSPIRE_EXPERIMENT_HIT` in `backend/tests/fixtures_data.py` to match the real INSPIRE experiment schema (`id: "1108541"`, `legacy_name: "CERN-LHC-ATLAS"`, `long_name: "{ATLAS}"`, string `description`, `accelerator: {"value": "LHC"}`).
  - Added `test_inspire_experiment_lookup_parses_real_schema_and_handles_missing` and updated `/api/collaborations/ATLAS` assertions in `test_api_discovery.py` and `test_live_providers.py`.

---

## 2. Verification Matrix (Re-run After Fixes)

| # | Check | Status | Evidence |
| --- | --- | --- | --- |
| 1 | `ruff` lint (`.\backend\.venv\Scripts\ruff.exe check backend`) | **PASS** | `All checks passed!` (exit code `0`). |
| 2 | Non-live `pytest` suite (`backend\tests -m "not live" -v`) | **PASS** | `33 passed, 1 deselected, 1 warning in 6.37s` (CORS: 5, Health: 1, HTTP cache/rate-limit: 6, Providers & normalization: 19, Discovery API flows: 2). |
| 3 | Live provider `pytest` suite (`backend\tests -m live -v`) | **PASS** | `1 passed, 33 deselected, 1 warning in 37.83s` (`test_live_scientific_providers_end_to_end`, including live `Higgs boson` legacy arXiv non-truncation and live `ATLAS` experiment lookup). |
| 4 | Live `Higgs boson` search & legacy arXiv distinctness | **PASS** | Backend `GET /api/search?q=Higgs+boson&page_size=20` (`200`): `total_items: 20`, `truncated_hep_ph_count: 0`, `duplicate_provider_badges: []`; distinct OpenAlex legacy IDs (`openalex:W2036766184` -> `hep-ph/0208209`, `openalex:W2102148302` -> `hep-ph/0009158`, `openalex:W2132060721` -> `hep-ph/9504378`) alongside INSPIRE legacy IDs (`hep-ph/0602211`, `hep-ph/9808287`, `hep-ph/9406281`, `hep-ph/0507296`). Verified in Chromium at `http://localhost:8080/search?q=Higgs+boson` (`200`, 0 truncated `"arXiv: hep-ph"`, 0 duplicate badges, 0 console/CORS errors). |
| 5 | Live `ATLAS` collaboration profile | **PASS** | Backend `GET /api/collaborations/ATLAS?page_size=5` (`200`): `inspire_recid: "1108541"`, `long_name: "ATLAS"`, `accelerator: "LHC"`, `experiment: "CERN-LHC-ATLAS"`, non-empty `description`, `urls` (`https://atlas.cern`, Twitter, Wikipedia), `publication_count: 9881`, `sources` (`inspire:1108541`), and 5 recent ATLAS papers. Verified in Chromium at `http://localhost:8080/collaborations/ATLAS` (`200`, 0 console/CORS errors). |
| 6 | Cross-provider deduplication & WLCG/CRIC routes | **PASS** | Live search for `1207.7214` across INSPIRE, arXiv, OpenAlex, and Crossref (`result_count: 1` each) merged `deduplicated_count: 3` into canonical `inspire:1124337` (`arxiv_id: "1207.7214"`, `doi: "10.1016/j.physletb.2012.08.020"`, `sources: ["inspire", "arxiv", "openalex", "crossref"]`). Existing WLCG routes (`/`, `/sites`, `/reconciliation`, `/checks`, `/map`, `/data`, `/data-flow`) returned HTTP `200`; live browser on `http://localhost:8080/` rendered `1229` centres (`GOCDB Live 799`, `BDII 28`, `OSG 434`) with 0 console/CORS errors. |
| 7 | Implementation & acceptance documentation | **PASS** | Updated `docs/IMPLEMENTATION_PLAN.md` and recorded acceptance evidence in `docs/MILESTONE2_ACCEPTANCE.md`. |
