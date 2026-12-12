"""OpenAlex REST API connector (works, authors, institutions, citations, OA links)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from infrascape.models import (
    AuthorProfile,
    AuthorRef,
    InstitutionProfile,
    InstitutionRef,
    Publication,
    ReferenceItem,
    SearchFilters,
    SourceAttribution,
)
from infrascape.providers.http import ProviderHttpClient, ProviderResponseError


def _short_openalex_id(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    return raw_id.rstrip("/").rsplit("/", 1)[-1]


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.lower() or None


def _clean_orcid(orcid: str | None) -> str | None:
    if not orcid:
        return None
    return orcid.rstrip("/").rsplit("/", 1)[-1] or None


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Reconstruct plain text abstract from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return None
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            if isinstance(pos, int):
                positions.append((pos, word))
    if not positions:
        return None
    positions.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positions).strip() or None


_MODERN_ARXIV_RE = re.compile(r"^\d{4}\.\d{4,5}$")
_LEGACY_ARXIV_RE = re.compile(r"^[a-z-]+(?:\.[a-z-]+)?/\d{7}$", flags=re.IGNORECASE)
_ARXIV_URL_RE = re.compile(
    r"https?://(?:[a-z0-9-]+\.)?arxiv\.org/(?:abs|pdf)/([^?#\s]+)",
    flags=re.IGNORECASE,
)


def extract_arxiv_id_from_url(url: str | None) -> tuple[str | None, str | None]:
    """Extract and validate a modern or legacy arXiv identifier + optional version from an arXiv URL."""
    if not url:
        return None, None
    decoded = unquote(url.strip())
    m = _ARXIV_URL_RE.search(decoded)
    if not m:
        return None, None

    raw_id = m.group(1).strip().rstrip("/")
    if raw_id.lower().endswith(".pdf"):
        raw_id = raw_id[:-4]
    raw_id = raw_id.removeprefix("arXiv:").removeprefix("arxiv:")

    version: str | None = None
    ver_match = re.match(r"^(.+?)(v\d+)$", raw_id, flags=re.IGNORECASE)
    if ver_match:
        raw_id = ver_match.group(1)
        version = ver_match.group(2).lower()

    if _MODERN_ARXIV_RE.match(raw_id):
        return raw_id, version
    if _LEGACY_ARXIV_RE.match(raw_id):
        return raw_id.lower(), version
    return None, None


@dataclass(slots=True)
class OpenAlexSearchOutput:
    total: int
    items: list[Publication]
    latency_ms: int
    cached: bool


def parse_openalex_work(work: dict[str, Any], retrieved_at: str) -> Publication:
    """Normalize one OpenAlex Work object into a Publication model."""
    full_id = str(work.get("id") or "").strip()
    short_id = _short_openalex_id(full_id)
    if not short_id:
        raise ProviderResponseError("openalex", "Missing OpenAlex work id")

    doi = _clean_doi(work.get("doi") or (work.get("ids") or {}).get("doi"))
    title = str(work.get("display_name") or work.get("title") or f"OpenAlex {short_id}").strip()
    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))

    authors: list[AuthorRef] = []
    inst_map: dict[str, InstitutionRef] = {}
    for auth in work.get("authorships") or []:
        author_obj = auth.get("author") or {}
        name = str(author_obj.get("display_name") or "").strip()
        if not name:
            continue
        oa_author_id = _short_openalex_id(author_obj.get("id"))
        orcid = _clean_orcid(author_obj.get("orcid"))
        aff_names: list[str] = []
        author_insts: list[InstitutionRef] = []
        for inst in auth.get("institutions") or []:
            iname = str(inst.get("display_name") or "").strip()
            if not iname:
                continue
            oa_inst_id = _short_openalex_id(inst.get("id"))
            ror = inst.get("ror")
            if isinstance(ror, str):
                ror = ror.rstrip("/").rsplit("/", 1)[-1]
            aff_names.append(iname)
            iref = InstitutionRef(
                name=iname,
                canonical_id=f"openalex:{oa_inst_id}" if oa_inst_id else None,
                ror=ror,
                openalex_id=oa_inst_id,
                country_code=inst.get("country_code"),
            )
            author_insts.append(iref)
            inst_map.setdefault(oa_inst_id or iname.lower(), iref)
        authors.append(
            AuthorRef(
                name=name,
                author_id=f"openalex:{oa_author_id}" if oa_author_id else (f"orcid:{orcid}" if orcid else None),
                orcid=orcid,
                openalex_id=oa_author_id,
                affiliations=aff_names,
                institutions=author_insts,
            )
        )

    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    journal = source_obj.get("display_name")
    biblio = work.get("biblio") or {}
    volume = biblio.get("volume")
    first_page = biblio.get("first_page")
    last_page = biblio.get("last_page")
    pages = f"{first_page}-{last_page}" if first_page and last_page else first_page

    oa_info = work.get("open_access") or {}
    open_access = bool(oa_info.get("is_oa"))
    pdf_url = primary_loc.get("pdf_url") or oa_info.get("oa_url")
    urls = [u for u in [full_id, primary_loc.get("landing_page_url"), pdf_url] if isinstance(u, str) and u]

    topics: list[str] = []
    for topic in work.get("topics") or work.get("concepts") or []:
        tname = topic.get("display_name")
        if isinstance(tname, str) and tname not in topics:
            topics.append(tname)

    refs: list[ReferenceItem] = []
    for ref_url in (work.get("referenced_works") or [])[:100]:
        ref_id = _short_openalex_id(ref_url)
        if ref_id:
            refs.append(
                ReferenceItem(
                    canonical_id=f"openalex:{ref_id}",
                    openalex_id=ref_id,
                    source_provider="openalex",
                )
            )

    arxiv_id: str | None = None
    arxiv_version: str | None = None
    for loc in work.get("locations") or []:
        for candidate_url in (loc.get("landing_page_url"), loc.get("pdf_url")):
            parsed_id, parsed_ver = extract_arxiv_id_from_url(
                str(candidate_url) if candidate_url else None
            )
            if parsed_id:
                arxiv_id = parsed_id
                arxiv_version = parsed_ver
                break
        if arxiv_id:
            break

    return Publication(
        canonical_id=f"openalex:{short_id}",
        arxiv_id=arxiv_id,
        arxiv_version=arxiv_version,
        doi=doi,
        openalex_id=short_id,
        title=title,
        abstract=abstract,
        authors=authors,
        institutions=list(inst_map.values()),
        publication_year=work.get("publication_year"),
        publication_date=work.get("publication_date"),
        document_type=work.get("type"),
        journal=str(journal) if journal else None,
        volume=str(volume) if volume else None,
        pages=str(pages) if pages else None,
        citation_count=int(work.get("cited_by_count") or 0),
        reference_count=len(work.get("referenced_works") or []),
        references=refs,
        topics=topics[:12],
        primary_category=topics[0] if topics else None,
        open_access=open_access,
        pdf_url=str(pdf_url) if pdf_url else None,
        urls=list(dict.fromkeys(urls)),
        sources=[
            SourceAttribution(
                provider="openalex",
                source_id=short_id,
                url=full_id or f"https://openalex.org/{short_id}",
                retrieved_at=retrieved_at,
            )
        ],
    )


class OpenAlexClient:
    """Async client for OpenAlex REST API."""

    def __init__(
        self,
        http: ProviderHttpClient,
        base_url: str = "https://api.openalex.org",
        *,
        email: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.api_key = api_key

    def _base_params(self) -> dict[str, str | int | float]:
        params: dict[str, str | int | float] = {}
        if self.email:
            params["mailto"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        return params

    async def search_works(
        self,
        filters: SearchFilters,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> OpenAlexSearchOutput:
        params = self._base_params()
        params["page"] = max(page, 1)
        params["per-page"] = min(max(page_size, 1), 50)

        filter_clauses: list[str] = []
        if filters.doi:
            filter_clauses.append(f"doi:https://doi.org/{_clean_doi(filters.doi)}")
        if filters.year_from is not None and filters.year_to is not None:
            filter_clauses.append(f"publication_year:{filters.year_from}-{filters.year_to}")
        elif filters.year_from is not None:
            filter_clauses.append(f"publication_year:>{filters.year_from - 1}")
        elif filters.year_to is not None:
            filter_clauses.append(f"publication_year:<{filters.year_to + 1}")
        if filters.min_citations is not None:
            filter_clauses.append(f"cited_by_count:>{max(filters.min_citations - 1, 0)}")

        search_terms = [
            t
            for t in [
                filters.q.strip(),
                filters.title,
                filters.author,
                filters.abstract,
                filters.institution,
                filters.collaboration,
                filters.topic,
            ]
            if t
        ]
        if search_terms:
            params["search"] = " ".join(search_terms)
        if filter_clauses:
            params["filter"] = ",".join(filter_clauses)

        if filters.sort == "date":
            params["sort"] = "publication_date:desc"
        elif filters.sort == "citations":
            params["sort"] = "cited_by_count:desc"
        elif search_terms:
            params["sort"] = "relevance_score:desc"

        res = await self.http.get("openalex", f"{self.base_url}/works", params=params)
        data = res.json()
        meta = data.get("meta") or {}
        retrieved_at = datetime.now(UTC).isoformat()
        items = [parse_openalex_work(w, retrieved_at) for w in (data.get("results") or [])]
        return OpenAlexSearchOutput(
            total=int(meta.get("count") or len(items)),
            items=items,
            latency_ms=res.latency_ms,
            cached=res.cached,
        )

    async def get_work_by_doi(self, doi: str) -> Publication | None:
        clean = _clean_doi(doi)
        if not clean:
            return None
        res = await self.http.get(
            "openalex",
            f"{self.base_url}/works/https://doi.org/{clean}",
            params=self._base_params(),
        )
        return parse_openalex_work(res.json(), datetime.now(UTC).isoformat())

    async def get_work(self, work_id: str) -> Publication:
        short = _short_openalex_id(work_id.removeprefix("openalex:")) or work_id
        res = await self.http.get(
            "openalex",
            f"{self.base_url}/works/{short}",
            params=self._base_params(),
        )
        return parse_openalex_work(res.json(), datetime.now(UTC).isoformat())

    async def get_citing_works(
        self, work_id: str, *, page: int = 1, page_size: int = 20
    ) -> OpenAlexSearchOutput:
        short = _short_openalex_id(work_id.removeprefix("openalex:")) or work_id
        params = self._base_params()
        params["filter"] = f"cites:{short}"
        params["sort"] = "cited_by_count:desc"
        params["page"] = max(page, 1)
        params["per-page"] = min(max(page_size, 1), 50)
        res = await self.http.get("openalex", f"{self.base_url}/works", params=params)
        data = res.json()
        retrieved_at = datetime.now(UTC).isoformat()
        items = [parse_openalex_work(w, retrieved_at) for w in (data.get("results") or [])]
        return OpenAlexSearchOutput(
            total=int((data.get("meta") or {}).get("count") or len(items)),
            items=items,
            latency_ms=res.latency_ms,
            cached=res.cached,
        )

    async def get_related_works(self, work_id: str, *, limit: int = 10) -> list[Publication]:
        short = _short_openalex_id(work_id.removeprefix("openalex:")) or work_id
        res = await self.http.get(
            "openalex",
            f"{self.base_url}/works/{short}",
            params=self._base_params(),
        )
        related_ids = [
            _short_openalex_id(r) for r in (res.json().get("related_works") or [])[:limit]
        ]
        related_ids = [rid for rid in related_ids if rid]
        if not related_ids:
            return []
        params = self._base_params()
        params["filter"] = f"openalex:{'|'.join(related_ids)}"
        params["per-page"] = len(related_ids)
        batch_res = await self.http.get("openalex", f"{self.base_url}/works", params=params)
        retrieved_at = datetime.now(UTC).isoformat()
        return [
            parse_openalex_work(w, retrieved_at)
            for w in (batch_res.json().get("results") or [])
        ]

    async def get_author(self, author_id: str) -> AuthorProfile:
        clean = author_id.strip()
        if clean.startswith("orcid:"):
            lookup = f"https://orcid.org/{clean.removeprefix('orcid:')}"
        else:
            lookup = clean.removeprefix("openalex:")
        res = await self.http.get(
            "openalex",
            f"{self.base_url}/authors/{lookup}",
            params=self._base_params(),
        )
        data = res.json()
        short = _short_openalex_id(data.get("id")) or lookup
        affs: list[InstitutionRef] = []
        for inst in data.get("last_known_institutions") or []:
            iname = str(inst.get("display_name") or "").strip()
            if iname:
                oa_inst = _short_openalex_id(inst.get("id"))
                affs.append(
                    InstitutionRef(
                        name=iname,
                        canonical_id=f"openalex:{oa_inst}" if oa_inst else None,
                        ror=_short_openalex_id(inst.get("ror")),
                        openalex_id=oa_inst,
                        country_code=inst.get("country_code"),
                    )
                )
        topics = [
            str(t.get("display_name"))
            for t in (data.get("topics") or [])[:8]
            if t.get("display_name")
        ]
        return AuthorProfile(
            author_id=f"openalex:{short}",
            name=str(data.get("display_name") or short),
            orcid=_clean_orcid(data.get("orcid")),
            openalex_id=short,
            affiliations=affs,
            research_areas=topics,
            works_count=data.get("works_count"),
            cited_by_count=data.get("cited_by_count"),
            sources=[
                SourceAttribution(
                    provider="openalex",
                    source_id=short,
                    url=str(data.get("id") or f"https://openalex.org/{short}"),
                    retrieved_at=datetime.now(UTC).isoformat(),
                )
            ],
        )

    async def search_institutions(self, query: str, *, size: int = 10) -> list[InstitutionProfile]:
        params = self._base_params()
        params["search"] = query.strip()
        params["per-page"] = min(max(size, 1), 25)
        res = await self.http.get("openalex", f"{self.base_url}/institutions", params=params)
        retrieved_at = datetime.now(UTC).isoformat()
        return [
            self._parse_institution(item, retrieved_at)
            for item in (res.json().get("results") or [])
        ]

    async def get_institution(self, inst_id: str) -> InstitutionProfile:
        clean = inst_id.strip().removeprefix("openalex:")
        res = await self.http.get(
            "openalex",
            f"{self.base_url}/institutions/{clean}",
            params=self._base_params(),
        )
        return self._parse_institution(res.json(), datetime.now(UTC).isoformat())

    def _parse_institution(self, data: dict[str, Any], retrieved_at: str) -> InstitutionProfile:
        short = _short_openalex_id(data.get("id")) or "unknown"
        geo = data.get("geo") or {}
        homepage = data.get("homepage_url")
        return InstitutionProfile(
            institution_id=f"openalex:{short}",
            name=str(data.get("display_name") or short),
            ror=_short_openalex_id(data.get("ror")),
            openalex_id=short,
            country=geo.get("country"),
            country_code=data.get("country_code") or geo.get("country_code"),
            city=geo.get("city"),
            urls=[str(homepage)] if homepage else [],
            works_count=data.get("works_count"),
            cited_by_count=data.get("cited_by_count"),
            sources=[
                SourceAttribution(
                    provider="openalex",
                    source_id=short,
                    url=str(data.get("id") or f"https://openalex.org/{short}"),
                    retrieved_at=retrieved_at,
                )
            ],
        )
