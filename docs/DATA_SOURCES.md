# INFRASCAPE Data Sources & Provenance Contract

Every external record ingested by INFRASCAPE preserves:
- Original provider identifier(s) and canonical source URL.
- Field-level source attribution (`field_provenance`: which provider supplied `title`, `abstract`, `authors`, `citation_count`, `references`, `full_text_url`, etc.).
- Retrieval timestamp and cache metadata.
- Raw upstream payload snapshot (when stored in ingestion cache) without destructive mutation.

**Rule**: If an upstream API fails, times out, or returns rate-limit errors (`429`/`5xx`), the backend **never** substitutes fake or hardcoded publications. Errors are surfaced explicitly via structured error payloads and `/api/health` provider diagnostics.

---

## 1. Scientific Literature Providers

### 1.1 INSPIRE-HEP API (Primary Source)
- **Documentation / Base URL**: `https://inspirehep.net/api`
- **Primary Endpoints**:
  - Literature search & record: `GET /literature`, `GET /literature/{control_number}`
  - Authors: `GET /authors`, `GET /authors/{control_number}`
  - Institutions: `GET /institutions`, `GET /institutions/{control_number}`
  - Experiments / Collaborations: `GET /experiments`
  - Citations: `GET /literature?q=refersto:recid:{control_number}`
- **Protocol / Format**: REST / JSON (or BibTeX/LaTeX-EU via `Accept` / `?format=bibtex`).
- **Key Extracted Fields**:
  - `control_number` (INSPIRE recid), `titles`, `abstracts`, `authors` (with `affiliations`, `ids` incl. ORCID / INSPIRE BAI), `collaborations`, `dois`, `arxiv_eprints`, `publication_info`, `citation_count`, `citation_count_without_self_citations`, `references` (with `record.$ref` recid and raw reference metadata), `inspire_categories`, `keywords`, `documents` / `urls` (for open-access PDF links).
- **Rate Limits & Resilience**:
  - Respect INSPIRE polite rate limits (token-bucket limiter + `User-Agent` header + exponential backoff on `429`/`503`, configurable timeout & TTL cache).
  - Supports INSPIRE query syntax (`a ...`, `t ...`, `d ...`, `de ...`, `earxiv:...`, `doi:...`, `cn:...`, `aff ...`) as well as normalized filter translation.

### 1.2 arXiv API (Preprints, Categories & Open-Access Full Text)
- **Documentation / Base URL**: `https://info.arxiv.org/help/api/` (`https://export.arxiv.org/api/query`)
- **Protocol / Format**: HTTP GET returning Atom 1.0 XML.
- **Key Extracted Fields**:
  - `id` (arXiv ID + version, e.g., `2401.12345v1`), `title`, `summary` (abstract), `authors`, `published`, `updated`, `arxiv:primary_category`, `category` tags, `arxiv:doi`, `arxiv:journal_ref`, `link[@title="pdf"]` (`https://arxiv.org/pdf/{id}`).
- **Rate Limits & Resilience**:
  - Strict adherence to arXiv API guidelines: minimum 3-second spacing between requests (`rate_limiter`), single concurrent connection, retry with backoff on transient errors.
- **Full-Text Role**:
  - Primary legal open-access PDF/HTML source for structure-aware RAG chunking when a paper has an arXiv identifier and open-access PDF/e-print.

### 1.3 OpenAlex API (Citation Graph, Concepts, Institutions & OA Status)
- **Documentation / Base URL**: `https://docs.openalex.org/` (`https://api.openalex.org`)
- **Protocol / Format**: REST / JSON.
- **Key Extracted Fields**:
  - `id` (OpenAlex Work ID), `doi`, `ids` (`pmid`, `mag`, `openalex`), `title`, `abstract_inverted_index` (reconstructed cleanly into plain text), `authorships` (author OpenAlex IDs, ORCIDs, `institutions` with ROR IDs & country codes), `publication_year`, `publication_date`, `cited_by_count`, `referenced_works`, `cited_by_api_url`, `related_works`, `primary_location` / `open_access` (`is_oa`, `oa_url`), `concepts` / `topics`.
- **Rate Limits & Resilience**:
  - Supports polite pool via `OPENALEX_EMAIL` (`mailto=...`) or `OPENALEX_API_KEY` env var; token-bucket rate limit (`<= 10 req/s`).

### 1.4 Crossref API (DOI Resolution, Publisher Metadata & Reference Verification)
- **Documentation / Base URL**: `https://api.crossref.org/`
- **Protocol / Format**: REST / JSON.
- **Key Extracted Fields**:
  - `DOI`, `title`, `abstract` (JATS XML tags stripped cleanly), `author` (ORCID, given, family, affiliation), `published-print` / `published-online` / `issued`, `container-title` (journal), `volume`, `issue`, `page`, `publisher`, `is-referenced-by-count`, `reference` list, `license`, `link`.
- **Rate Limits & Resilience**:
  - Polite pool via `CROSSREF_MAILTO` (`User-Agent: INFRASCAPE/1.0 (mailto:...)`), respects `X-Rate-Limit-Limit` / `X-Rate-Limit-Interval` headers.

---

## 2. Cross-Provider Normalization & Deduplication Strategy

Records representing the same publication across INSPIRE-HEP, arXiv, OpenAlex, and Crossref are deduplicated and merged non-destructively using a deterministic identifier hierarchy:

1. **Primary Match Keys**:
   - Normalized `DOI` (lowercase, stripped of `https://doi.org/` prefix).
   - Normalized `arXiv ID` (stripped of `arXiv:` prefix and optional `vN` version suffix for canonical grouping while preserving versioned IDs in provenance).
   - `INSPIRE control_number` (`inspire:{recid}`).
   - `OpenAlex ID` (`https://openalex.org/W...`).
2. **Secondary Fuzzy Fallback (only when identifiers are absent)**:
   - Exact normalized title hash + publication year + first author surname overlap, flagged as inferred match in provenance.
3. **Field Precedence & Attribution**:
   - **HEP metadata, collaborations, experiment tags, INSPIRE categories**: INSPIRE-HEP primary.
   - **Preprint abstract & OA PDF URL**: arXiv / INSPIRE documents.
   - **Global citation counts, ROR institutions, interdisciplinary topics**: OpenAlex.
   - **Publisher journal/volume/page & DOI canonical bibliometrics**: Crossref.
   - Every merged field stores `provenance` entries (`provider`, `provider_id`, `source_url`, `retrieved_at`) and records conflicts rather than silently discarding alternate values.

---

## 3. Existing WLCG Infrastructure Data Sources (Preserved)

The existing WLCG CRIC POC sources in `src/lib/pipeline/providers/` remain documented and operational:
1. **GOCDB** (`https://goc.egi.eu/gocdbpi/public/?method=get_site_list`) — Live REST/XML.
2. **OSG Topology** (`https://topology.opensciencegrid.org/rgsummary/xml`) — Live HTTP/XML.
3. **BDII / GLUE2** (`ldap://sbdii.ui.savba.sk:2170/o=glue`) — Captured 28-record snapshot (`src/lib/pipeline/providers/bdii-snapshot.ts`) unless `BDII_BRIDGE_URL` is configured.
