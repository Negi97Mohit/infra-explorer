"""arXiv Atom API connector (preprints, categories, and open-access PDF links)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime

from infrascape.models import AuthorRef, Publication, SearchFilters, SourceAttribution
from infrascape.providers.http import ProviderHttpClient, ProviderResponseError

ATOM_NS = "{http://www.w3.org/2005/Atom}"
OPENSEARCH_NS = "{http://a9.com/-/spec/opensearch/1.1/}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def _norm_ws(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text).strip()
    return cleaned or None


def _extract_arxiv_id(raw_url_or_id: str) -> tuple[str, str | None]:
    raw = raw_url_or_id.strip()
    if "/abs/" in raw:
        raw = raw.split("/abs/", 1)[1]
    raw = raw.removeprefix("arXiv:").removeprefix("arxiv:")
    m = re.match(r"^(.+?)(v\d+)$", raw, flags=re.IGNORECASE)
    if m:
        return m.group(1), m.group(2).lower()
    return raw, None


def build_arxiv_query(filters: SearchFilters) -> tuple[str | None, str | None]:
    """Return (search_query, id_list) for arXiv Atom API."""
    if filters.arxiv_id:
        base_id, _ = _extract_arxiv_id(filters.arxiv_id)
        return None, base_id

    parts: list[str] = []
    if filters.q.strip():
        q_clean = filters.q.strip().replace('"', "")
        parts.append(f"all:{q_clean}")
    if filters.title:
        parts.append(f'ti:"{filters.title.strip()}"')
    if filters.author:
        parts.append(f'au:"{filters.author.strip()}"')
    if filters.abstract:
        parts.append(f'abs:"{filters.abstract.strip()}"')
    if filters.topic:
        t = filters.topic.strip()
        if "." in t or t.startswith(("hep-", "cs.")):
            parts.append(f"cat:{t}")
        else:
            parts.append(f'all:"{t}"')
    if filters.collaboration:
        parts.append(f'all:"{filters.collaboration.strip()}"')
    if filters.doi:
        parts.append(f'all:"{filters.doi.strip()}"')

    if not parts:
        return "cat:hep-ph OR cat:hep-ex OR cat:hep-th OR cat:hep-lat", None
    return " AND ".join(parts), None


@dataclass(slots=True)
class ArxivSearchOutput:
    total: int
    items: list[Publication]
    latency_ms: int
    cached: bool


def parse_arxiv_feed(xml_text: str, retrieved_at: str) -> tuple[int, list[Publication]]:
    """Parse an arXiv Atom XML payload into normalized Publication objects."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ProviderResponseError("arxiv", f"Malformed arXiv XML: {exc}") from exc

    total_el = root.find(f"{OPENSEARCH_NS}totalResults")
    total = int(total_el.text.strip()) if total_el is not None and total_el.text else 0

    items: list[Publication] = []
    for entry in root.findall(f"{ATOM_NS}entry"):
        id_el = entry.find(f"{ATOM_NS}id")
        if id_el is None or not id_el.text:
            continue
        raw_entry_url = id_el.text.strip()
        arxiv_id, version = _extract_arxiv_id(raw_entry_url)
        if not arxiv_id:
            continue

        title = _norm_ws(entry.findtext(f"{ATOM_NS}title"))
        if not title:
            continue
        # arXiv returns a placeholder error entry with title "Error" for invalid IDs
        if title.lower() == "error" and "arxiv.org/api/errors" in raw_entry_url:
            summary_err = _norm_ws(entry.findtext(f"{ATOM_NS}summary")) or "arXiv API error"
            raise ProviderResponseError("arxiv", summary_err)

        abstract = _norm_ws(entry.findtext(f"{ATOM_NS}summary"))
        published = _norm_ws(entry.findtext(f"{ATOM_NS}published"))
        pub_year = int(published[:4]) if published and published[:4].isdigit() else None

        authors: list[AuthorRef] = []
        for auth_el in entry.findall(f"{ATOM_NS}author"):
            name = _norm_ws(auth_el.findtext(f"{ATOM_NS}name"))
            if not name:
                continue
            affs = [
                a
                for a in (_norm_ws(el.text) for el in auth_el.findall(f"{ARXIV_NS}affiliation"))
                if a
            ]
            authors.append(AuthorRef(name=name, affiliations=affs))

        primary_cat_el = entry.find(f"{ARXIV_NS}primary_category")
        primary_cat = primary_cat_el.attrib.get("term") if primary_cat_el is not None else None
        topics: list[str] = []
        for cat_el in entry.findall(f"{ATOM_NS}category"):
            term = cat_el.attrib.get("term")
            if term and term not in topics:
                topics.append(term)

        doi = _norm_ws(entry.findtext(f"{ARXIV_NS}doi"))
        if doi:
            doi = doi.lower()
        journal_ref = _norm_ws(entry.findtext(f"{ARXIV_NS}journal_ref"))

        pdf_url: str | None = None
        urls: list[str] = [f"https://arxiv.org/abs/{arxiv_id}"]
        for link_el in entry.findall(f"{ATOM_NS}link"):
            href = link_el.attrib.get("href")
            if not href:
                continue
            if link_el.attrib.get("title") == "pdf" or link_el.attrib.get("type") == "application/pdf":
                pdf_url = href
            if href not in urls:
                urls.append(href)
        if pdf_url is None:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"

        items.append(
            Publication(
                canonical_id=f"arxiv:{arxiv_id}",
                arxiv_id=arxiv_id,
                arxiv_version=version,
                doi=doi,
                title=title,
                abstract=abstract,
                authors=authors,
                publication_year=pub_year,
                publication_date=published[:10] if published else None,
                document_type="preprint",
                journal=journal_ref,
                topics=topics,
                primary_category=primary_cat or (topics[0] if topics else None),
                open_access=True,
                pdf_url=pdf_url,
                urls=urls,
                sources=[
                    SourceAttribution(
                        provider="arxiv",
                        source_id=f"{arxiv_id}{version or ''}",
                        url=f"https://arxiv.org/abs/{arxiv_id}",
                        retrieved_at=retrieved_at,
                    )
                ],
            )
        )

    return total or len(items), items


class ArxivClient:
    """Async client for arXiv Atom API."""

    def __init__(
        self,
        http: ProviderHttpClient,
        base_url: str = "https://export.arxiv.org/api/query",
    ) -> None:
        self.http = http
        self.base_url = base_url

    async def search(
        self,
        filters: SearchFilters,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> ArxivSearchOutput:
        search_query, id_list = build_arxiv_query(filters)
        start = max(page - 1, 0) * page_size
        params: dict[str, str | int | float] = {
            "start": start,
            "max_results": min(max(page_size, 1), 50),
        }
        if id_list:
            params["id_list"] = id_list
        else:
            assert search_query is not None
            params["search_query"] = search_query
            params["sortBy"] = "submittedDate" if filters.sort == "date" else "relevance"
            params["sortOrder"] = "descending"

        res = await self.http.get("arxiv", self.base_url, params=params)
        retrieved_at = datetime.now(UTC).isoformat()
        total, items = parse_arxiv_feed(res.body, retrieved_at)
        return ArxivSearchOutput(
            total=total,
            items=items,
            latency_ms=res.latency_ms,
            cached=res.cached,
        )

    async def get_by_id(self, arxiv_id: str) -> Publication | None:
        base_id, _ = _extract_arxiv_id(arxiv_id)
        res = await self.http.get(
            "arxiv",
            self.base_url,
            params={"id_list": base_id, "max_results": 1},
        )
        _, items = parse_arxiv_feed(res.body, datetime.now(UTC).isoformat())
        return items[0] if items else None
