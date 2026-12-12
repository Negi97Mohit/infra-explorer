"""Crossref REST API connector (DOI resolution, publisher metadata, references)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from infrascape.models import (
    AuthorRef,
    Publication,
    ReferenceItem,
    SearchFilters,
    SourceAttribution,
)
from infrascape.providers.http import ProviderHttpClient, ProviderResponseError

_TAG_RE = re.compile(r"<[^>]+>")


def strip_jats_xml(text: str | None) -> str | None:
    """Strip JATS XML tags from Crossref abstracts safely."""
    if not text:
        return None
    unescaped = html.unescape(text)
    stripped = _TAG_RE.sub(" ", unescaped)
    normalized = re.sub(r"\s+", " ", stripped).strip()
    return normalized or None


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.lower() or None


def _extract_date_parts(msg: dict[str, Any]) -> tuple[int | None, str | None]:
    for key in ("published-print", "published-online", "issued", "created"):
        obj = msg.get(key) or {}
        parts = obj.get("date-parts") or []
        if parts and isinstance(parts[0], list) and parts[0]:
            dp = parts[0]
            year = int(dp[0]) if isinstance(dp[0], int) else None
            if year is None:
                continue
            if len(dp) >= 3:
                return year, f"{year:04d}-{int(dp[1]):02d}-{int(dp[2]):02d}"
            if len(dp) == 2:
                return year, f"{year:04d}-{int(dp[1]):02d}"
            return year, f"{year:04d}"
    return None, None


@dataclass(slots=True)
class CrossrefSearchOutput:
    total: int
    items: list[Publication]
    latency_ms: int
    cached: bool


def parse_crossref_work(msg: dict[str, Any], retrieved_at: str) -> Publication:
    """Normalize one Crossref work message into a Publication model."""
    doi = _clean_doi(msg.get("DOI"))
    if not doi:
        raise ProviderResponseError("crossref", "Missing DOI in Crossref work payload")

    titles = msg.get("title") or []
    title = str(titles[0]).strip() if titles else f"DOI {doi}"
    abstract = strip_jats_xml(msg.get("abstract"))

    authors: list[AuthorRef] = []
    for a in msg.get("author") or []:
        given = str(a.get("given") or "").strip()
        family = str(a.get("family") or "").strip()
        name = str(a.get("name") or f"{given} {family}".strip()).strip()
        if not name:
            continue
        orcid = a.get("ORCID")
        if isinstance(orcid, str):
            orcid = orcid.rstrip("/").rsplit("/", 1)[-1]
        affs = [
            str(af.get("name")).strip()
            for af in (a.get("affiliation") or [])
            if af.get("name")
        ]
        authors.append(
            AuthorRef(
                name=name,
                author_id=f"orcid:{orcid}" if orcid else None,
                orcid=orcid,
                affiliations=affs,
            )
        )

    pub_year, pub_date = _extract_date_parts(msg)
    containers = msg.get("container-title") or []
    journal = str(containers[0]).strip() if containers else None

    pdf_url = None
    urls: list[str] = [f"https://doi.org/{doi}"]
    if isinstance(msg.get("URL"), str) and msg["URL"] not in urls:
        urls.append(msg["URL"])
    for link in msg.get("link") or []:
        href = link.get("URL")
        if isinstance(href, str) and href:
            if href not in urls:
                urls.append(href)
            if pdf_url is None and "pdf" in str(link.get("content-type") or "").lower():
                pdf_url = href

    refs: list[ReferenceItem] = []
    for ref in (msg.get("reference") or [])[:100]:
        ref_doi = _clean_doi(ref.get("DOI"))
        ref_year = None
        if ref.get("year") and str(ref["year"]).isdigit():
            ref_year = int(ref["year"])
        ref_authors = [str(ref["author"]).strip()] if ref.get("author") else []
        refs.append(
            ReferenceItem(
                canonical_id=f"doi:{ref_doi}" if ref_doi else None,
                doi=ref_doi,
                title=ref.get("article-title") or ref.get("volume-title"),
                authors=ref_authors,
                year=ref_year,
                raw_label=ref.get("unstructured"),
                source_provider="crossref",
            )
        )

    subjects = [str(s) for s in (msg.get("subject") or []) if isinstance(s, str)]
    return Publication(
        canonical_id=f"doi:{doi}",
        doi=doi,
        title=title,
        abstract=abstract,
        authors=authors,
        publication_year=pub_year,
        publication_date=pub_date,
        document_type=msg.get("type"),
        journal=journal,
        volume=str(msg.get("volume")) if msg.get("volume") else None,
        pages=str(msg.get("page")) if msg.get("page") else None,
        publisher=str(msg.get("publisher")) if msg.get("publisher") else None,
        citation_count=int(msg.get("is-referenced-by-count") or 0),
        reference_count=int(msg.get("reference-count") or len(refs)),
        references=refs,
        topics=subjects,
        primary_category=subjects[0] if subjects else None,
        open_access=bool(pdf_url),
        pdf_url=pdf_url,
        urls=urls,
        sources=[
            SourceAttribution(
                provider="crossref",
                source_id=doi,
                url=f"https://api.crossref.org/works/{doi}",
                retrieved_at=retrieved_at,
            )
        ],
    )


class CrossrefClient:
    """Async client for Crossref REST API."""

    def __init__(
        self,
        http: ProviderHttpClient,
        base_url: str = "https://api.crossref.org",
        *,
        mailto: str | None = None,
    ) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.mailto = mailto

    def _headers(self) -> dict[str, str]:
        if self.mailto:
            return {
                "User-Agent": f"INFRASCAPE/0.2 (https://github.com/Negi97Mohit/infra-explorer; mailto:{self.mailto})"
            }
        return {}

    async def get_by_doi(self, doi: str) -> Publication | None:
        clean = _clean_doi(doi)
        if not clean:
            return None
        params: dict[str, str | int | float] = {}
        if self.mailto:
            params["mailto"] = self.mailto
        res = await self.http.get(
            "crossref",
            f"{self.base_url}/works/{clean}",
            params=params or None,
            headers=self._headers(),
        )
        msg = res.json().get("message")
        if not isinstance(msg, dict):
            raise ProviderResponseError("crossref", "Missing message object in Crossref response")
        return parse_crossref_work(msg, datetime.now(UTC).isoformat())

    async def search_works(
        self,
        filters: SearchFilters,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> CrossrefSearchOutput:
        if filters.doi:
            pub = await self.get_by_doi(filters.doi)
            return CrossrefSearchOutput(
                total=1 if pub else 0,
                items=[pub] if pub else [],
                latency_ms=0,
                cached=False,
            )

        params: dict[str, str | int | float] = {
            "rows": min(max(page_size, 1), 50),
            "offset": max(page - 1, 0) * min(max(page_size, 1), 50),
        }
        if self.mailto:
            params["mailto"] = self.mailto

        query_parts = [t for t in [filters.q.strip(), filters.abstract, filters.collaboration, filters.topic] if t]
        if query_parts:
            params["query"] = " ".join(query_parts)
        if filters.title:
            params["query.title"] = filters.title
        if filters.author:
            params["query.author"] = filters.author
        if filters.institution:
            params["query.affiliation"] = filters.institution

        filter_clauses: list[str] = []
        if filters.year_from is not None:
            filter_clauses.append(f"from-pub-date:{filters.year_from}-01-01")
        if filters.year_to is not None:
            filter_clauses.append(f"until-pub-date:{filters.year_to}-12-31")
        if filter_clauses:
            params["filter"] = ",".join(filter_clauses)

        params["sort"] = {
            "relevance": "score",
            "date": "published",
            "citations": "is-referenced-by-count",
        }[filters.sort]
        params["order"] = "desc"

        res = await self.http.get(
            "crossref",
            f"{self.base_url}/works",
            params=params,
            headers=self._headers(),
        )
        msg = res.json().get("message") or {}
        retrieved_at = datetime.now(UTC).isoformat()
        items = [
            parse_crossref_work(item, retrieved_at)
            for item in (msg.get("items") or [])
            if item.get("DOI")
        ]
        return CrossrefSearchOutput(
            total=int(msg.get("total-results") or len(items)),
            items=items,
            latency_ms=res.latency_ms,
            cached=res.cached,
        )
