"""Application service layer orchestrating scientific providers, caching, and persistence."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime

import structlog

from infrascape.config import Settings
from infrascape.db import Database
from infrascape.models import (
    AuthorProfile,
    CollaborationProfile,
    InstitutionProfile,
    PaginatedPublications,
    ProviderEndpointCheck,
    ProviderExecutionStatus,
    ProviderName,
    Publication,
    ReferencesResponse,
    SavedPublicationEntry,
    SearchFilters,
    SearchHistoryEntry,
    SearchResponse,
)
from infrascape.providers.arxiv import ArxivClient
from infrascape.providers.crossref import CrossrefClient
from infrascape.providers.http import ProviderError, ProviderHttpClient
from infrascape.providers.inspire import InspireClient
from infrascape.providers.openalex import OpenAlexClient
from infrascape.services.cache import HttpResponseCache
from infrascape.services.normalization import (
    deduplicate_publications,
    merge_publication_group,
    to_summary,
)

logger = structlog.get_logger(__name__)


def _normalize_lookup_id(raw: str) -> tuple[str, str]:
    """Parse canonical or native publication identifiers into (kind, value)."""
    val = raw.strip()
    lower = val.lower()
    if lower.startswith("inspire:"):
        return "inspire", val[8:]
    if lower.startswith("arxiv:"):
        return "arxiv", re.sub(r"v\d+$", "", val[6:], flags=re.IGNORECASE)
    if lower.startswith("doi:"):
        return "doi", val[4:].lower()
    if lower.startswith("openalex:"):
        return "openalex", val[9:]
    if val.isdigit():
        return "inspire", val
    if val.startswith("10.") and "/" in val:
        return "doi", val.lower()
    if re.match(r"^\d{4}\.\d{4,5}(v\d+)?$", val, flags=re.IGNORECASE) or "/" in val:
        return "arxiv", re.sub(r"v\d+$", "", val, flags=re.IGNORECASE)
    if re.match(r"^W\d+$", val, flags=re.IGNORECASE):
        return "openalex", val.upper()
    return "unknown", val


def _matches_filters(pub: Publication, f: SearchFilters) -> bool:
    if f.year_from is not None and (
        pub.publication_year is None or pub.publication_year < f.year_from
    ):
        return False
    if f.year_to is not None and (
        pub.publication_year is None or pub.publication_year > f.year_to
    ):
        return False
    if f.min_citations is not None and pub.citation_count < f.min_citations:
        return False
    return not (
        f.document_type
        and pub.document_type
        and f.document_type.lower() not in pub.document_type.lower()
    )


def _relevance_key(pub: Publication, filters: SearchFilters) -> tuple[float, int, str]:
    q = filters.q.strip().lower()
    title_l = pub.title.lower()
    score = 0.0
    if pub.inspire_recid:
        score += 3.0
    score += len(pub.sources) * 1.5
    if q:
        if q in title_l:
            score += 5.0
        for tok in q.split():
            if len(tok) >= 3 and tok in title_l:
                score += 1.0
            elif len(tok) >= 3 and pub.abstract and tok in pub.abstract.lower():
                score += 0.4
    if pub.citation_count > 0:
        score += min(3.0, pub.citation_count / 100.0)
    return (score, pub.publication_year or 0, pub.title)


class LiteratureService:
    """Unified discovery, enrichment, profile, and citation service."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        http_client: ProviderHttpClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.cache = HttpResponseCache(db, default_ttl_seconds=settings.infrascape_cache_ttl_seconds)
        self._owns_http = http_client is None
        self.http = http_client or ProviderHttpClient(
            self.cache,
            timeout_seconds=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
        )
        self.inspire = InspireClient(self.http, settings.inspire_api_base_url)
        self.arxiv = ArxivClient(self.http, settings.arxiv_api_base_url)
        self.openalex = OpenAlexClient(
            self.http,
            settings.openalex_api_base_url,
            email=settings.openalex_email,
            api_key=settings.openalex_api_key.get_secret_value()
            if settings.openalex_api_key
            else None,
        )
        self.crossref = CrossrefClient(
            self.http,
            settings.crossref_api_base_url,
            mailto=settings.crossref_mailto,
        )

    async def aclose(self) -> None:
        if self._owns_http:
            await self.http.aclose()

    def _upsert_publications(self, pubs: list[Publication]) -> None:
        if not pubs:
            return
        with self.db.connection() as conn:
            for pub in pubs:
                conn.execute(
                    """
                    INSERT INTO publications (
                        canonical_id, inspire_recid, arxiv_id, doi, openalex_id,
                        title, abstract, publication_year, publication_date,
                        document_type, citation_count, record_json, provenance_json,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                    ON CONFLICT(canonical_id) DO UPDATE SET
                        inspire_recid = COALESCE(excluded.inspire_recid, publications.inspire_recid),
                        arxiv_id = COALESCE(excluded.arxiv_id, publications.arxiv_id),
                        doi = COALESCE(excluded.doi, publications.doi),
                        openalex_id = COALESCE(excluded.openalex_id, publications.openalex_id),
                        title = excluded.title,
                        abstract = COALESCE(excluded.abstract, publications.abstract),
                        publication_year = COALESCE(excluded.publication_year, publications.publication_year),
                        publication_date = COALESCE(excluded.publication_date, publications.publication_date),
                        document_type = COALESCE(excluded.document_type, publications.document_type),
                        citation_count = MAX(excluded.citation_count, publications.citation_count),
                        record_json = excluded.record_json,
                        provenance_json = excluded.provenance_json,
                        updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                    """,
                    (
                        pub.canonical_id,
                        pub.inspire_recid,
                        pub.arxiv_id,
                        pub.doi,
                        pub.openalex_id,
                        pub.title,
                        pub.abstract,
                        pub.publication_year,
                        pub.publication_date,
                        pub.document_type,
                        pub.citation_count,
                        pub.model_dump_json(),
                        json.dumps([fp.model_dump() for fp in pub.field_provenance]),
                    ),
                )
            conn.commit()

    def _get_stored_publication(self, identifier: str) -> Publication | None:
        kind, val = _normalize_lookup_id(identifier)
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT record_json FROM publications WHERE canonical_id = ?",
                (identifier.strip(),),
            ).fetchone()
            if row is None and kind == "inspire":
                row = conn.execute(
                    "SELECT record_json FROM publications WHERE inspire_recid = ?",
                    (val,),
                ).fetchone()
            elif row is None and kind == "arxiv":
                row = conn.execute(
                    "SELECT record_json FROM publications WHERE arxiv_id = ?",
                    (val,),
                ).fetchone()
            elif row is None and kind == "doi":
                row = conn.execute(
                    "SELECT record_json FROM publications WHERE doi = ?",
                    (val,),
                ).fetchone()
            elif row is None and kind == "openalex":
                row = conn.execute(
                    "SELECT record_json FROM publications WHERE openalex_id = ?",
                    (val,),
                ).fetchone()
        if row is None:
            return None
        return Publication.model_validate_json(row["record_json"])

    async def search(self, filters: SearchFilters) -> SearchResponse:
        selected = set(filters.sources)
        statuses: list[ProviderExecutionStatus] = []
        collected: list[Publication] = []
        provider_totals: list[int] = []

        async def run_provider(name: ProviderName) -> tuple[ProviderExecutionStatus, list[Publication], int]:
            if name not in selected:
                return ProviderExecutionStatus(provider=name, status="skipped"), [], 0
            if filters.inspire_id and name != "inspire":
                return ProviderExecutionStatus(provider=name, status="skipped"), [], 0
            if filters.collaboration and name in {"crossref", "openalex"} and not filters.q:
                # Crossref/OpenAlex have no native HEP collaboration filter unless combined with text
                pass
            try:
                if name == "inspire":
                    out = await self.inspire.search_literature(
                        filters, page=filters.page, page_size=filters.page_size
                    )
                    return (
                        ProviderExecutionStatus(
                            provider="inspire",
                            status="ok",
                            latency_ms=out.latency_ms,
                            result_count=len(out.items),
                            cached=out.cached,
                        ),
                        out.items,
                        out.total,
                    )
                if name == "arxiv":
                    out_ax = await self.arxiv.search(
                        filters, page=filters.page, page_size=filters.page_size
                    )
                    return (
                        ProviderExecutionStatus(
                            provider="arxiv",
                            status="ok",
                            latency_ms=out_ax.latency_ms,
                            result_count=len(out_ax.items),
                            cached=out_ax.cached,
                        ),
                        out_ax.items,
                        out_ax.total,
                    )
                if name == "openalex":
                    out_oa = await self.openalex.search_works(
                        filters, page=filters.page, page_size=filters.page_size
                    )
                    return (
                        ProviderExecutionStatus(
                            provider="openalex",
                            status="ok",
                            latency_ms=out_oa.latency_ms,
                            result_count=len(out_oa.items),
                            cached=out_oa.cached,
                        ),
                        out_oa.items,
                        out_oa.total,
                    )
                out_cr = await self.crossref.search_works(
                    filters, page=filters.page, page_size=filters.page_size
                )
                return (
                    ProviderExecutionStatus(
                        provider="crossref",
                        status="ok",
                        latency_ms=out_cr.latency_ms,
                        result_count=len(out_cr.items),
                        cached=out_cr.cached,
                    ),
                    out_cr.items,
                    out_cr.total,
                )
            except ProviderError as exc:
                logger.warning("search.provider_failed", provider=name, error=exc.message)
                return (
                    ProviderExecutionStatus(provider=name, status="error", error=exc.message),
                    [],
                    0,
                )

        results = await asyncio.gather(
            run_provider("inspire"),
            run_provider("arxiv"),
            run_provider("openalex"),
            run_provider("crossref"),
        )
        for st, items, total in results:
            statuses.append(st)
            collected.extend(items)
            if st.status == "ok":
                provider_totals.append(total)

        merged = deduplicate_publications(collected)
        filtered = [pub for pub in merged if _matches_filters(pub, filters)]

        if filters.sort == "date":
            filtered.sort(
                key=lambda p: (p.publication_date or str(p.publication_year or 0), p.citation_count),
                reverse=True,
            )
        elif filters.sort == "citations":
            filtered.sort(key=lambda p: (p.citation_count, p.publication_year or 0), reverse=True)
        else:
            filtered.sort(key=lambda p: _relevance_key(p, filters), reverse=True)

        self._upsert_publications(filtered)
        summaries = [to_summary(p) for p in filtered[: filters.page_size]]
        deduped_removed = max(0, len(collected) - len(merged))

        mode = "advanced" if any([
            filters.title,
            filters.author,
            filters.institution,
            filters.collaboration,
            filters.doi,
            filters.arxiv_id,
            filters.inspire_id,
            filters.year_from,
            filters.year_to,
            filters.min_citations,
        ]) else "traditional"
        self.db.record_search_history(
            query=filters.q or filters.title or filters.author or filters.doi or filters.arxiv_id or filters.collaboration or "",
            search_mode=mode,
            filters=filters.model_dump(exclude={"q"}),
            result_count=len(summaries),
        )

        estimated_total = max(provider_totals) if provider_totals else len(filtered)
        return SearchResponse(
            query=filters,
            total=max(estimated_total, len(filtered)),
            page=filters.page,
            page_size=filters.page_size,
            items=summaries,
            providers=statuses,
            deduplicated_count=deduped_removed,
        )

    async def get_publication(self, identifier: str, *, enrich: bool = True) -> Publication:
        kind, val = _normalize_lookup_id(identifier)
        stored = self._get_stored_publication(identifier)

        # If stored record already has multi-source enrichment and references, return directly
        if stored is not None and (not enrich or len(stored.sources) >= 2):
            return stored

        records: list[Publication] = [stored] if stored else []
        captured_errors: list[ProviderError] = []

        if kind == "inspire":
            try:
                records.append(await self.inspire.get_literature(val))
            except ProviderError as exc:
                captured_errors.append(exc)
        elif kind == "arxiv":
            try:
                ins = await self.inspire.search_literature(SearchFilters(arxiv_id=val), page_size=1)
                records.extend(ins.items)
            except ProviderError as exc:
                captured_errors.append(exc)
            try:
                ax = await self.arxiv.get_by_id(val)
                if ax:
                    records.append(ax)
            except ProviderError as exc:
                captured_errors.append(exc)
        elif kind == "doi":
            try:
                ins = await self.inspire.search_literature(SearchFilters(doi=val), page_size=1)
                records.extend(ins.items)
            except ProviderError as exc:
                captured_errors.append(exc)
            try:
                oa = await self.openalex.get_work_by_doi(val)
                if oa:
                    records.append(oa)
            except ProviderError as exc:
                captured_errors.append(exc)
            try:
                cr = await self.crossref.get_by_doi(val)
                if cr:
                    records.append(cr)
            except ProviderError as exc:
                captured_errors.append(exc)
        elif kind == "openalex":
            try:
                records.append(await self.openalex.get_work(val))
            except ProviderError as exc:
                captured_errors.append(exc)
        else:
            # Try INSPIRE recid fallback
            try:
                records.append(await self.inspire.get_literature(val))
            except ProviderError as exc:
                captured_errors.append(exc)

        if not records:
            if len(captured_errors) == 1:
                raise captured_errors[0]
            if captured_errors and all(e.status_code != 404 for e in captured_errors):
                raise captured_errors[0]
            detail = (
                "; ".join(e.message for e in captured_errors)
                if captured_errors
                else f"Publication '{identifier}' not found"
            )
            raise ProviderError("inspire", detail, status_code=404)

        merged_base = merge_publication_group(deduplicate_publications(records))

        if enrich:
            enrichment_tasks = []
            have_providers = {s.provider for s in merged_base.sources}
            if merged_base.arxiv_id and "arxiv" not in have_providers:
                enrichment_tasks.append(self.arxiv.get_by_id(merged_base.arxiv_id))
            if merged_base.doi and "openalex" not in have_providers:
                enrichment_tasks.append(self.openalex.get_work_by_doi(merged_base.doi))
            if merged_base.doi and "crossref" not in have_providers:
                enrichment_tasks.append(self.crossref.get_by_doi(merged_base.doi))
            if enrichment_tasks:
                extra = await asyncio.gather(*enrichment_tasks, return_exceptions=True)
                extra_pubs = [r for r in extra if isinstance(r, Publication)]
                if extra_pubs:
                    merged_base = merge_publication_group([merged_base, *extra_pubs])

        self._upsert_publications([merged_base])
        return merged_base

    async def get_references(
        self, identifier: str, *, page: int = 1, page_size: int = 25
    ) -> ReferencesResponse:
        pub = await self.get_publication(identifier, enrich=True)
        start = max(page - 1, 0) * page_size
        return ReferencesResponse(
            canonical_id=pub.canonical_id,
            total=len(pub.references),
            page=page,
            page_size=page_size,
            items=pub.references[start : start + page_size],
        )

    async def get_citations(
        self, identifier: str, *, page: int = 1, page_size: int = 20
    ) -> PaginatedPublications:
        pub = await self.get_publication(identifier, enrich=True)
        collected: list[Publication] = []
        statuses: list[ProviderExecutionStatus] = []
        totals: list[int] = []

        if pub.inspire_recid:
            try:
                out = await self.inspire.get_citations(
                    pub.inspire_recid, page=page, page_size=page_size
                )
                collected.extend(out.items)
                totals.append(out.total)
                statuses.append(
                    ProviderExecutionStatus(
                        provider="inspire",
                        status="ok",
                        latency_ms=out.latency_ms,
                        result_count=len(out.items),
                        cached=out.cached,
                    )
                )
            except ProviderError as exc:
                statuses.append(
                    ProviderExecutionStatus(provider="inspire", status="error", error=exc.message)
                )

        if pub.openalex_id:
            try:
                out_oa = await self.openalex.get_citing_works(
                    pub.openalex_id, page=page, page_size=page_size
                )
                collected.extend(out_oa.items)
                totals.append(out_oa.total)
                statuses.append(
                    ProviderExecutionStatus(
                        provider="openalex",
                        status="ok",
                        latency_ms=out_oa.latency_ms,
                        result_count=len(out_oa.items),
                        cached=out_oa.cached,
                    )
                )
            except ProviderError as exc:
                statuses.append(
                    ProviderExecutionStatus(provider="openalex", status="error", error=exc.message)
                )

        deduped = deduplicate_publications(collected)
        self._upsert_publications(deduped)
        return PaginatedPublications(
            total=max(totals) if totals else len(deduped),
            page=page,
            page_size=page_size,
            items=[to_summary(p) for p in deduped[:page_size]],
            providers=statuses,
        )

    async def get_related_papers(
        self, identifier: str, *, limit: int = 10
    ) -> PaginatedPublications:
        pub = await self.get_publication(identifier, enrich=True)
        related: list[Publication] = []
        statuses: list[ProviderExecutionStatus] = []

        if pub.openalex_id:
            try:
                oa_rel = await self.openalex.get_related_works(pub.openalex_id, limit=limit)
                related.extend(oa_rel)
                statuses.append(
                    ProviderExecutionStatus(
                        provider="openalex", status="ok", result_count=len(oa_rel)
                    )
                )
            except ProviderError as exc:
                statuses.append(
                    ProviderExecutionStatus(provider="openalex", status="error", error=exc.message)
                )

        if len(related) < limit:
            topic_query = " ".join(pub.topics[:2]) if pub.topics else pub.title.split(":")[0]
            try:
                ins_rel = await self.inspire.search_literature(
                    SearchFilters(q=topic_query, sort="citations"),
                    page=1,
                    page_size=limit + 2,
                )
                for candidate in ins_rel.items:
                    if candidate.canonical_id != pub.canonical_id:
                        related.append(candidate)
                statuses.append(
                    ProviderExecutionStatus(
                        provider="inspire",
                        status="ok",
                        latency_ms=ins_rel.latency_ms,
                        result_count=len(ins_rel.items),
                        cached=ins_rel.cached,
                    )
                )
            except ProviderError as exc:
                statuses.append(
                    ProviderExecutionStatus(provider="inspire", status="error", error=exc.message)
                )

        deduped = [
            p
            for p in deduplicate_publications(related)
            if p.canonical_id != pub.canonical_id
        ][:limit]
        self._upsert_publications(deduped)
        return PaginatedPublications(
            total=len(deduped),
            page=1,
            page_size=limit,
            items=[to_summary(p) for p in deduped],
            providers=statuses,
        )

    async def search_authors(self, query: str, *, size: int = 10) -> list[AuthorProfile]:
        return await self.inspire.search_authors(query, size=size)

    async def get_author(self, author_id: str) -> AuthorProfile:
        if author_id.startswith(("openalex:", "orcid:")):
            return await self.openalex.get_author(author_id)
        return await self.inspire.get_author(author_id)

    async def get_author_publications(
        self, author_id: str, *, page: int = 1, page_size: int = 20
    ) -> PaginatedPublications:
        profile = await self.get_author(author_id)
        if profile.inspire_bai:
            q = f"a {profile.inspire_bai}"
            out = await self.inspire.search_literature(
                SearchFilters(q=q, sort="citations"), page=page, page_size=page_size
            )
            self._upsert_publications(out.items)
            return PaginatedPublications(
                total=out.total,
                page=page,
                page_size=page_size,
                items=[to_summary(p) for p in out.items],
                providers=[
                    ProviderExecutionStatus(
                        provider="inspire",
                        status="ok",
                        latency_ms=out.latency_ms,
                        result_count=len(out.items),
                        cached=out.cached,
                    )
                ],
            )
        out_ins = await self.inspire.search_literature(
            SearchFilters(author=profile.name, sort="citations"),
            page=page,
            page_size=page_size,
        )
        self._upsert_publications(out_ins.items)
        return PaginatedPublications(
            total=out_ins.total,
            page=page,
            page_size=page_size,
            items=[to_summary(p) for p in out_ins.items],
            providers=[
                ProviderExecutionStatus(
                    provider="inspire",
                    status="ok",
                    latency_ms=out_ins.latency_ms,
                    result_count=len(out_ins.items),
                    cached=out_ins.cached,
                )
            ],
        )

    async def search_institutions(self, query: str, *, size: int = 10) -> list[InstitutionProfile]:
        try:
            return await self.inspire.search_institutions(query, size=size)
        except ProviderError:
            return await self.openalex.search_institutions(query, size=size)

    async def get_institution(self, institution_id: str) -> InstitutionProfile:
        if institution_id.startswith("openalex:"):
            return await self.openalex.get_institution(institution_id)
        return await self.inspire.get_institution(institution_id)

    async def get_institution_publications(
        self, institution_id: str, *, page: int = 1, page_size: int = 20
    ) -> PaginatedPublications:
        inst = await self.get_institution(institution_id)
        aff_query = inst.legacy_name or inst.name
        out = await self.inspire.search_literature(
            SearchFilters(institution=aff_query, sort="date"),
            page=page,
            page_size=page_size,
        )
        self._upsert_publications(out.items)
        return PaginatedPublications(
            total=out.total,
            page=page,
            page_size=page_size,
            items=[to_summary(p) for p in out.items],
            providers=[
                ProviderExecutionStatus(
                    provider="inspire",
                    status="ok",
                    latency_ms=out.latency_ms,
                    result_count=len(out.items),
                    cached=out.cached,
                )
            ],
        )

    async def get_collaboration(
        self, name: str, *, page: int = 1, page_size: int = 20
    ) -> tuple[CollaborationProfile, PaginatedPublications]:
        exp_task = self.inspire.get_experiment(name)
        pubs_task = self.inspire.search_literature(
            SearchFilters(collaboration=name, sort="date"),
            page=page,
            page_size=page_size,
        )
        exp_res, pubs_res = await asyncio.gather(exp_task, pubs_task, return_exceptions=True)
        if isinstance(pubs_res, BaseException):
            if isinstance(pubs_res, ProviderError):
                raise pubs_res
            raise ProviderError("inspire", str(pubs_res))

        if isinstance(exp_res, BaseException):
            if isinstance(exp_res, ProviderError):
                logger.warning(
                    "collaboration.experiment_lookup_failed",
                    name=name,
                    error=exp_res.message,
                )
            else:
                raise exp_res

        self._upsert_publications(pubs_res.items)
        profile = (
            exp_res
            if isinstance(exp_res, CollaborationProfile)
            else CollaborationProfile(name=name, publication_count=pubs_res.total)
        )
        profile.publication_count = pubs_res.total
        return profile, PaginatedPublications(
            total=pubs_res.total,
            page=page,
            page_size=page_size,
            items=[to_summary(p) for p in pubs_res.items],
            providers=[
                ProviderExecutionStatus(
                    provider="inspire",
                    status="ok",
                    latency_ms=pubs_res.latency_ms,
                    result_count=len(pubs_res.items),
                    cached=pubs_res.cached,
                )
            ],
        )

    async def check_providers_health(self) -> list[ProviderEndpointCheck]:
        """Run lightweight probes against all 4 scientific providers."""
        checked_at = datetime.now(UTC).isoformat()

        async def probe_inspire() -> ProviderEndpointCheck:
            try:
                out = await self.inspire.search_literature(
                    SearchFilters(q="Higgs", sort="citations"), page=1, page_size=1
                )
                return ProviderEndpointCheck(
                    provider="inspire",
                    name="INSPIRE-HEP",
                    base_url=self.settings.inspire_api_base_url,
                    status="healthy",
                    latency_ms=out.latency_ms,
                    rate_limit_rule="0.25s min interval",
                    cache_entries=self.db.count_cache_entries("inspire"),
                    checked_at=checked_at,
                    sample_count=out.total,
                )
            except ProviderError as exc:
                return ProviderEndpointCheck(
                    provider="inspire",
                    name="INSPIRE-HEP",
                    base_url=self.settings.inspire_api_base_url,
                    status="error",
                    rate_limit_rule="0.25s min interval",
                    cache_entries=self.db.count_cache_entries("inspire"),
                    checked_at=checked_at,
                    error=exc.message,
                )

        async def probe_arxiv() -> ProviderEndpointCheck:
            try:
                out = await self.arxiv.search(
                    SearchFilters(arxiv_id="1207.7214"), page=1, page_size=1
                )
                return ProviderEndpointCheck(
                    provider="arxiv",
                    name="arXiv API",
                    base_url=self.settings.arxiv_api_base_url,
                    status="healthy",
                    latency_ms=out.latency_ms,
                    rate_limit_rule="3.0s min interval (arXiv guideline)",
                    cache_entries=self.db.count_cache_entries("arxiv"),
                    checked_at=checked_at,
                    sample_count=out.total,
                )
            except ProviderError as exc:
                return ProviderEndpointCheck(
                    provider="arxiv",
                    name="arXiv API",
                    base_url=self.settings.arxiv_api_base_url,
                    status="error",
                    rate_limit_rule="3.0s min interval (arXiv guideline)",
                    cache_entries=self.db.count_cache_entries("arxiv"),
                    checked_at=checked_at,
                    error=exc.message,
                )

        async def probe_openalex() -> ProviderEndpointCheck:
            try:
                out = await self.openalex.search_works(
                    SearchFilters(q="Higgs boson"), page=1, page_size=1
                )
                return ProviderEndpointCheck(
                    provider="openalex",
                    name="OpenAlex",
                    base_url=self.settings.openalex_api_base_url,
                    status="healthy",
                    latency_ms=out.latency_ms,
                    rate_limit_rule="0.12s min interval (polite pool)",
                    cache_entries=self.db.count_cache_entries("openalex"),
                    checked_at=checked_at,
                    sample_count=out.total,
                )
            except ProviderError as exc:
                return ProviderEndpointCheck(
                    provider="openalex",
                    name="OpenAlex",
                    base_url=self.settings.openalex_api_base_url,
                    status="error",
                    rate_limit_rule="0.12s min interval (polite pool)",
                    cache_entries=self.db.count_cache_entries("openalex"),
                    checked_at=checked_at,
                    error=exc.message,
                )

        async def probe_crossref() -> ProviderEndpointCheck:
            try:
                out = await self.crossref.search_works(
                    SearchFilters(q="Large Hadron Collider"), page=1, page_size=1
                )
                return ProviderEndpointCheck(
                    provider="crossref",
                    name="Crossref",
                    base_url=self.settings.crossref_api_base_url,
                    status="healthy",
                    latency_ms=out.latency_ms,
                    rate_limit_rule="0.15s min interval (polite pool)",
                    cache_entries=self.db.count_cache_entries("crossref"),
                    checked_at=checked_at,
                    sample_count=out.total,
                )
            except ProviderError as exc:
                return ProviderEndpointCheck(
                    provider="crossref",
                    name="Crossref",
                    base_url=self.settings.crossref_api_base_url,
                    status="error",
                    rate_limit_rule="0.15s min interval (polite pool)",
                    cache_entries=self.db.count_cache_entries("crossref"),
                    checked_at=checked_at,
                    error=exc.message,
                )

        return list(
            await asyncio.gather(
                probe_inspire(),
                probe_arxiv(),
                probe_openalex(),
                probe_crossref(),
            )
        )

    def save_publication(self, canonical_id: str, notes: str = "", tags: list[str] | None = None) -> None:
        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO saved_publications (canonical_id, notes, tags_json)
                VALUES (?, ?, ?)
                ON CONFLICT(canonical_id) DO UPDATE SET
                    notes = excluded.notes,
                    tags_json = excluded.tags_json
                """,
                (canonical_id, notes, json.dumps(tags or [])),
            )
            conn.commit()

    def delete_saved_publication(self, canonical_id: str) -> None:
        with self.db.connection() as conn:
            conn.execute("DELETE FROM saved_publications WHERE canonical_id = ?", (canonical_id,))
            conn.commit()

    def list_saved_publications(self) -> list[SavedPublicationEntry]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT s.canonical_id, s.notes, s.tags_json, s.saved_at, p.record_json
                FROM saved_publications s
                LEFT JOIN publications p ON p.canonical_id = s.canonical_id
                ORDER BY s.saved_at DESC
                """
            ).fetchall()
        out: list[SavedPublicationEntry] = []
        for r in rows:
            pub_summary = None
            title = None
            if r["record_json"]:
                pub = Publication.model_validate_json(r["record_json"])
                pub_summary = to_summary(pub)
                title = pub.title
            out.append(
                SavedPublicationEntry(
                    canonical_id=r["canonical_id"],
                    title=title,
                    notes=r["notes"] or "",
                    tags=json.loads(r["tags_json"] or "[]"),
                    saved_at=r["saved_at"],
                    publication=pub_summary,
                )
            )
        return out

    def list_search_history(self, limit: int = 30) -> list[SearchHistoryEntry]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, query, search_mode, filters_json, result_count, created_at
                FROM search_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            SearchHistoryEntry(
                id=int(r["id"]),
                query=r["query"],
                search_mode=r["search_mode"],
                filters=json.loads(r["filters_json"] or "{}"),
                result_count=int(r["result_count"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]
