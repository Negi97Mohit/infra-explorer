"""INSPIRE-HEP REST API connector (primary HEP literature, authors, institutions, experiments)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from infrascape.models import (
    AuthorProfile,
    AuthorRef,
    CollaborationProfile,
    InstitutionProfile,
    InstitutionRef,
    Publication,
    ReferenceItem,
    SearchFilters,
    SourceAttribution,
)
from infrascape.providers.http import ProviderHttpClient, ProviderResponseError

_RECID_RE = re.compile(r"/(\d+)/?$")


def _extract_recid(ref: str | None) -> str | None:
    if not ref:
        return None
    m = _RECID_RE.search(ref.strip())
    return m.group(1) if m else None


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.lower() or None


def _clean_arxiv(arxiv_id: str | None) -> tuple[str | None, str | None]:
    if not arxiv_id:
        return None, None
    raw = arxiv_id.strip()
    if raw.lower().startswith("arxiv:"):
        raw = raw[6:].strip()
    m = re.match(r"^(.+?)(v\d+)$", raw, flags=re.IGNORECASE)
    if m:
        return m.group(1), m.group(2).lower()
    return raw or None, None


def _parse_year(date_str: str | None) -> int | None:
    if not date_str:
        return None
    m = re.match(r"^(\d{4})", date_str.strip())
    return int(m.group(1)) if m else None


def _quote_term(value: str) -> str:
    escaped = value.replace('"', '\\"').strip()
    return f'"{escaped}"' if " " in escaped else escaped


def build_inspire_query(filters: SearchFilters) -> str:
    """Translate structured SearchFilters into INSPIRE-HEP search syntax."""
    if filters.inspire_id:
        recid = filters.inspire_id.strip().removeprefix("inspire:")
        return f"recid:{recid}"
    if filters.doi:
        return f"doi:{_clean_doi(filters.doi)}"
    if filters.arxiv_id:
        base_id, _ = _clean_arxiv(filters.arxiv_id)
        if base_id:
            return f"eprint:{base_id}"

    clauses: list[str] = []
    if filters.q.strip():
        clauses.append(filters.q.strip())
    if filters.title:
        clauses.append(f"t {_quote_term(filters.title)}")
    if filters.author:
        clauses.append(f"a {_quote_term(filters.author)}")
    if filters.abstract:
        clauses.append(f"abs {_quote_term(filters.abstract)}")
    if filters.institution:
        clauses.append(f"aff {_quote_term(filters.institution)}")
    if filters.collaboration:
        clauses.append(f"cn {_quote_term(filters.collaboration)}")
    if filters.topic:
        clauses.append(f"k {_quote_term(filters.topic)}")
    if filters.document_type:
        clauses.append(f"tc {filters.document_type.strip()}")
    if filters.year_from is not None and filters.year_to is not None:
        clauses.append(f"de {filters.year_from}->{filters.year_to}")
    elif filters.year_from is not None:
        clauses.append(f"de >= {filters.year_from}")
    elif filters.year_to is not None:
        clauses.append(f"de <= {filters.year_to}")
    if filters.min_citations is not None:
        clauses.append(f"citedby:count >= {filters.min_citations}")

    return " and ".join(clauses) if clauses else "*"


@dataclass(slots=True)
class InspireSearchOutput:
    total: int
    items: list[Publication]
    latency_ms: int
    cached: bool


def parse_inspire_literature_hit(hit: dict[str, Any], retrieved_at: str) -> Publication:
    """Normalize one INSPIRE /literature hit into a Publication model."""
    meta = hit.get("metadata") or {}
    recid = str(hit.get("id") or meta.get("control_number") or "").strip()
    if not recid:
        raise ProviderResponseError("inspire", "Missing INSPIRE control_number in hit")

    titles = meta.get("titles") or []
    title = next(
        (str(t.get("title", "")).strip() for t in titles if t.get("title")),
        f"INSPIRE Record {recid}",
    )

    abstracts = meta.get("abstracts") or []
    abstract = next(
        (str(a.get("value", "")).strip() for a in abstracts if a.get("value")),
        None,
    )

    dois = meta.get("dois") or []
    doi = _clean_doi(next((str(d.get("value", "")) for d in dois if d.get("value")), None))

    eprints = meta.get("arxiv_eprints") or []
    raw_arxiv = next((str(e.get("value", "")) for e in eprints if e.get("value")), None)
    arxiv_id, arxiv_ver = _clean_arxiv(raw_arxiv)
    arxiv_cats: list[str] = []
    for ep in eprints:
        for cat in ep.get("categories") or []:
            if isinstance(cat, str) and cat not in arxiv_cats:
                arxiv_cats.append(cat)

    authors: list[AuthorRef] = []
    institutions_map: dict[str, InstitutionRef] = {}
    for raw_author in meta.get("authors") or []:
        full_name = str(raw_author.get("full_name") or "").strip()
        if not full_name:
            continue
        bai = None
        orcid = None
        for aid in raw_author.get("ids") or []:
            schema = str(aid.get("schema") or "").upper()
            val = str(aid.get("value") or "").strip()
            if schema == "INSPIRE BAI" and val:
                bai = val
            elif schema == "ORCID" and val:
                orcid = val
        author_recid = _extract_recid((raw_author.get("record") or {}).get("$ref"))
        aff_names: list[str] = []
        author_insts: list[InstitutionRef] = []
        for aff in raw_author.get("affiliations") or []:
            aff_val = str(aff.get("value") or "").strip()
            inst_recid = _extract_recid((aff.get("record") or {}).get("$ref"))
            if aff_val:
                aff_names.append(aff_val)
                inst_key = inst_recid or aff_val.lower()
                inst_ref = InstitutionRef(
                    name=aff_val,
                    canonical_id=f"inspire:{inst_recid}" if inst_recid else None,
                    inspire_recid=inst_recid,
                )
                author_insts.append(inst_ref)
                institutions_map.setdefault(inst_key, inst_ref)
        author_id = (
            f"inspire:{author_recid}"
            if author_recid
            else (f"bai:{bai}" if bai else (f"orcid:{orcid}" if orcid else None))
        )
        authors.append(
            AuthorRef(
                name=full_name,
                author_id=author_id,
                inspire_bai=bai,
                inspire_recid=author_recid,
                orcid=orcid,
                affiliations=aff_names,
                institutions=author_insts,
            )
        )

    collaborations = [
        str(c.get("value")).strip()
        for c in (meta.get("collaborations") or [])
        if c.get("value")
    ]

    pub_info_list = meta.get("publication_info") or []
    first_pub = pub_info_list[0] if pub_info_list else {}
    journal = first_pub.get("journal_title")
    volume = first_pub.get("journal_volume")
    pages = first_pub.get("page_start")
    if pages and first_pub.get("page_end"):
        pages = f"{pages}-{first_pub['page_end']}"
    pub_date = meta.get("earliest_date") or meta.get("preprint_date")
    pub_year = first_pub.get("year") or _parse_year(pub_date)

    doc_types = meta.get("document_type") or []
    document_type = str(doc_types[0]) if doc_types else None

    topics: list[str] = []
    for cat in meta.get("inspire_categories") or []:
        term = cat.get("term")
        if isinstance(term, str) and term not in topics:
            topics.append(term)
    for kw in meta.get("keywords") or []:
        val = kw.get("value")
        if isinstance(val, str) and val not in topics:
            topics.append(val)

    urls: list[str] = [f"https://inspirehep.net/literature/{recid}"]
    pdf_url: str | None = None
    for doc in meta.get("documents") or []:
        doc_url = doc.get("url")
        if isinstance(doc_url, str) and doc_url:
            if doc_url not in urls:
                urls.append(doc_url)
            if pdf_url is None and ("pdf" in doc_url.lower() or doc.get("fulltext")):
                pdf_url = doc_url
    if pdf_url is None and arxiv_id:
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"

    references: list[ReferenceItem] = []
    for raw_ref in meta.get("references") or []:
        ref_recid = _extract_recid((raw_ref.get("record") or {}).get("$ref"))
        ref_body = raw_ref.get("reference") or {}
        ref_title_obj = ref_body.get("title") or {}
        ref_title = ref_title_obj.get("title") if isinstance(ref_title_obj, dict) else None
        ref_dois = ref_body.get("dois") or []
        ref_doi = _clean_doi(ref_dois[0]) if ref_dois else None
        ref_arxiv, _ = _clean_arxiv(ref_body.get("arxiv_eprint"))
        ref_authors = [
            str(a.get("full_name")).strip()
            for a in (ref_body.get("authors") or [])
            if a.get("full_name")
        ]
        ref_pub = ref_body.get("publication_info") or {}
        ref_year = ref_pub.get("year") if isinstance(ref_pub, dict) else None
        ref_canonical = (
            f"inspire:{ref_recid}"
            if ref_recid
            else (
                f"doi:{ref_doi}"
                if ref_doi
                else (f"arxiv:{ref_arxiv}" if ref_arxiv else None)
            )
        )
        references.append(
            ReferenceItem(
                canonical_id=ref_canonical,
                inspire_recid=ref_recid,
                arxiv_id=ref_arxiv,
                doi=ref_doi,
                title=ref_title,
                authors=ref_authors,
                year=ref_year,
                raw_label=ref_body.get("label") or ref_body.get("misc", [None])[0] if isinstance(ref_body.get("misc"), list) else ref_body.get("label"),
                source_provider="inspire",
            )
        )

    source_url = f"https://inspirehep.net/api/literature/{recid}"
    return Publication(
        canonical_id=f"inspire:{recid}",
        inspire_recid=recid,
        arxiv_id=arxiv_id,
        arxiv_version=arxiv_ver,
        doi=doi,
        title=title,
        abstract=abstract,
        authors=authors,
        collaborations=collaborations,
        institutions=list(institutions_map.values()),
        publication_year=pub_year,
        publication_date=str(pub_date) if pub_date else None,
        document_type=document_type,
        journal=str(journal) if journal else None,
        volume=str(volume) if volume else None,
        pages=str(pages) if pages else None,
        citation_count=int(meta.get("citation_count") or 0),
        citation_count_without_self_citations=meta.get("citation_count_without_self_citations"),
        reference_count=len(references),
        references=references,
        topics=topics,
        primary_category=arxiv_cats[0] if arxiv_cats else (topics[0] if topics else None),
        open_access=bool(pdf_url or arxiv_id),
        pdf_url=pdf_url,
        urls=urls,
        sources=[
            SourceAttribution(
                provider="inspire",
                source_id=recid,
                url=source_url,
                retrieved_at=retrieved_at,
            )
        ],
    )


class InspireClient:
    """Async client for INSPIRE-HEP API."""

    def __init__(
        self,
        http: ProviderHttpClient,
        base_url: str = "https://inspirehep.net/api",
    ) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")

    async def search_literature(
        self,
        filters: SearchFilters,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> InspireSearchOutput:
        q = build_inspire_query(filters)
        sort_param = {
            "relevance": "bestmatch",
            "date": "mostrecent",
            "citations": "mostcited",
        }[filters.sort]
        params: dict[str, str | int | float] = {
            "q": q,
            "size": min(max(page_size, 1), 100),
            "page": max(page, 1),
            "sort": sort_param,
        }
        res = await self.http.get("inspire", f"{self.base_url}/literature", params=params)
        data = res.json()
        hits_obj = data.get("hits") or {}
        total = int(hits_obj.get("total") or 0)
        retrieved_at = datetime.now(UTC).isoformat()
        items = [
            parse_inspire_literature_hit(hit, retrieved_at)
            for hit in (hits_obj.get("hits") or [])
        ]
        return InspireSearchOutput(
            total=total,
            items=items,
            latency_ms=res.latency_ms,
            cached=res.cached,
        )

    async def get_literature(self, recid: str) -> Publication:
        clean_id = recid.strip().removeprefix("inspire:")
        res = await self.http.get("inspire", f"{self.base_url}/literature/{clean_id}")
        retrieved_at = datetime.now(UTC).isoformat()
        return parse_inspire_literature_hit(res.json(), retrieved_at)

    async def get_citations(
        self, recid: str, *, page: int = 1, page_size: int = 20
    ) -> InspireSearchOutput:
        clean_id = recid.strip().removeprefix("inspire:")
        params: dict[str, str | int | float] = {
            "q": f"refersto:recid:{clean_id}",
            "size": min(max(page_size, 1), 100),
            "page": max(page, 1),
            "sort": "mostcited",
        }
        res = await self.http.get("inspire", f"{self.base_url}/literature", params=params)
        data = res.json()
        hits_obj = data.get("hits") or {}
        retrieved_at = datetime.now(UTC).isoformat()
        return InspireSearchOutput(
            total=int(hits_obj.get("total") or 0),
            items=[
                parse_inspire_literature_hit(h, retrieved_at)
                for h in (hits_obj.get("hits") or [])
            ],
            latency_ms=res.latency_ms,
            cached=res.cached,
        )

    async def search_authors(self, query: str, *, size: int = 10) -> list[AuthorProfile]:
        res = await self.http.get(
            "inspire",
            f"{self.base_url}/authors",
            params={"q": query.strip(), "size": min(max(size, 1), 50)},
        )
        data = res.json()
        retrieved_at = datetime.now(UTC).isoformat()
        return [
            self._parse_author_hit(hit, retrieved_at)
            for hit in ((data.get("hits") or {}).get("hits") or [])
        ]

    async def get_author(self, author_id: str) -> AuthorProfile:
        clean = author_id.strip()
        if clean.startswith("inspire:"):
            clean = clean[len("inspire:") :]
            url = f"{self.base_url}/authors/{clean}"
            res = await self.http.get("inspire", url)
            return self._parse_author_hit(res.json(), datetime.now(UTC).isoformat())
        if clean.startswith("bai:"):
            bai = clean[len("bai:") :]
            res = await self.http.get(
                "inspire", f"{self.base_url}/authors", params={"q": f"ids.value:{bai}", "size": 1}
            )
            hits = (res.json().get("hits") or {}).get("hits") or []
            if not hits:
                raise ProviderResponseError("inspire", f"Author BAI '{bai}' not found", 404)
            return self._parse_author_hit(hits[0], datetime.now(UTC).isoformat())
        url = f"{self.base_url}/authors/{clean}"
        res = await self.http.get("inspire", url)
        return self._parse_author_hit(res.json(), datetime.now(UTC).isoformat())

    def _parse_author_hit(self, hit: dict[str, Any], retrieved_at: str) -> AuthorProfile:
        meta = hit.get("metadata") or {}
        recid = str(hit.get("id") or meta.get("control_number") or "").strip()
        name_obj = meta.get("name") or {}
        name = str(
            name_obj.get("preferred_name") or name_obj.get("value") or f"Author {recid}"
        ).strip()
        bai = None
        orcid = None
        for aid in meta.get("ids") or []:
            schema = str(aid.get("schema") or "").upper()
            val = str(aid.get("value") or "").strip()
            if schema == "INSPIRE BAI" and val:
                bai = val
            elif schema == "ORCID" and val:
                orcid = val
        affiliations: list[InstitutionRef] = []
        for pos in meta.get("positions") or []:
            inst_name = str(pos.get("institution") or "").strip()
            inst_recid = _extract_recid((pos.get("record") or {}).get("$ref"))
            if inst_name:
                affiliations.append(
                    InstitutionRef(
                        name=inst_name,
                        canonical_id=f"inspire:{inst_recid}" if inst_recid else None,
                        inspire_recid=inst_recid,
                    )
                )
        areas = [str(a) for a in (meta.get("arxiv_categories") or []) if isinstance(a, str)]
        return AuthorProfile(
            author_id=f"inspire:{recid}" if recid else (f"bai:{bai}" if bai else name),
            name=name,
            inspire_bai=bai,
            inspire_recid=recid or None,
            orcid=orcid,
            affiliations=affiliations,
            research_areas=areas,
            sources=[
                SourceAttribution(
                    provider="inspire",
                    source_id=recid or bai or name,
                    url=f"https://inspirehep.net/authors/{recid}" if recid else "https://inspirehep.net/authors",
                    retrieved_at=retrieved_at,
                )
            ],
        )

    async def search_institutions(
        self, query: str, *, size: int = 10
    ) -> list[InstitutionProfile]:
        res = await self.http.get(
            "inspire",
            f"{self.base_url}/institutions",
            params={"q": query.strip() or "*", "size": min(max(size, 1), 50)},
        )
        data = res.json()
        retrieved_at = datetime.now(UTC).isoformat()
        return [
            self._parse_institution_hit(hit, retrieved_at)
            for hit in ((data.get("hits") or {}).get("hits") or [])
        ]

    async def get_institution(self, institution_id: str) -> InstitutionProfile:
        clean = institution_id.strip().removeprefix("inspire:")
        res = await self.http.get("inspire", f"{self.base_url}/institutions/{clean}")
        return self._parse_institution_hit(res.json(), datetime.now(UTC).isoformat())

    def _parse_institution_hit(
        self, hit: dict[str, Any], retrieved_at: str
    ) -> InstitutionProfile:
        meta = hit.get("metadata") or {}
        recid = str(hit.get("id") or meta.get("control_number") or "").strip()
        legacy = meta.get("legacy_ICN")
        names = meta.get("institution_hierarchy") or []
        primary_name = (
            next((str(n.get("name")).strip() for n in names if n.get("name")), None)
            or legacy
            or f"Institution {recid}"
        )
        addrs = meta.get("addresses") or []
        first_addr = addrs[0] if addrs else {}
        country = first_addr.get("country")
        country_code = first_addr.get("country_code")
        cities = first_addr.get("cities") or []
        city = str(cities[0]) if cities else None
        ror = None
        for ext in meta.get("external_system_identifiers") or []:
            if str(ext.get("schema") or "").upper() == "ROR":
                ror = str(ext.get("value") or "").strip()
        urls = [str(u.get("value")) for u in (meta.get("urls") or []) if u.get("value")]
        return InstitutionProfile(
            institution_id=f"inspire:{recid}",
            name=primary_name,
            legacy_name=str(legacy) if legacy else None,
            inspire_recid=recid,
            ror=ror,
            country=str(country) if country else None,
            country_code=str(country_code) if country_code else None,
            city=city,
            urls=urls,
            sources=[
                SourceAttribution(
                    provider="inspire",
                    source_id=recid,
                    url=f"https://inspirehep.net/institutions/{recid}",
                    retrieved_at=retrieved_at,
                )
            ],
        )

    async def get_experiment(self, name: str) -> CollaborationProfile | None:
        clean_name = name.strip()
        if not clean_name:
            return None

        # INSPIRE experiments index short names at `experiment.short_name` (e.g. ATLAS -> CERN-LHC-ATLAS),
        # while legacy_name holds the full hierarchy string (e.g. CERN-LHC-ATLAS).
        queries = [
            f"experiment.short_name:{_quote_term(clean_name)}",
            f"legacy_name:{_quote_term(clean_name)}",
            _quote_term(clean_name),
        ]
        hit: dict[str, Any] | None = None
        for q in queries:
            res = await self.http.get(
                "inspire",
                f"{self.base_url}/experiments",
                params={"q": q, "size": 5},
            )
            hits = (res.json().get("hits") or {}).get("hits") or []
            if not hits:
                continue
            hit = self._pick_best_experiment_hit(hits, clean_name)
            if hit is not None:
                break

        if hit is None:
            return None
        return self._parse_experiment_hit(hit, clean_name, datetime.now(UTC).isoformat())

    def _pick_best_experiment_hit(
        self, hits: list[dict[str, Any]], name: str
    ) -> dict[str, Any] | None:
        target = name.strip().lower()
        for h in hits:
            m = h.get("metadata") or {}
            exp = m.get("experiment") or {}
            short = str(exp.get("short_name") or "").strip().lower() if isinstance(exp, dict) else ""
            val = str(exp.get("value") or "").strip().lower() if isinstance(exp, dict) else ""
            legacy = str(m.get("legacy_name") or "").strip().lower()
            if target in {short, val, legacy}:
                return h
        return hits[0]

    def _parse_experiment_hit(
        self, hit: dict[str, Any], fallback_name: str, retrieved_at: str
    ) -> CollaborationProfile:
        meta = hit.get("metadata") or {}
        recid = str(hit.get("id") or meta.get("control_number") or "").strip()

        acc_obj = meta.get("accelerator")
        acc = acc_obj.get("value") if isinstance(acc_obj, dict) else None

        raw_desc = meta.get("description")
        description: str | None = None
        if isinstance(raw_desc, str):
            description = raw_desc.strip() or None
        elif isinstance(raw_desc, list) and raw_desc:
            first_desc = raw_desc[0]
            if isinstance(first_desc, dict):
                description = str(first_desc.get("value") or "").strip() or None
            elif isinstance(first_desc, str):
                description = first_desc.strip() or None

        raw_long = meta.get("long_name")
        long_name: str | None = None
        if isinstance(raw_long, str):
            long_name = raw_long.strip()
        elif isinstance(raw_long, list) and raw_long:
            long_name = str(raw_long[0]).strip()
        if long_name and long_name.startswith("{") and long_name.endswith("}"):
            long_name = long_name[1:-1].strip() or None

        exp_obj = meta.get("experiment")
        exp_val = (
            str(exp_obj.get("value") or exp_obj.get("short_name") or "").strip()
            if isinstance(exp_obj, dict)
            else None
        )
        legacy_name = str(meta.get("legacy_name") or "").strip() or None
        display_name = exp_val or legacy_name or fallback_name

        urls = [str(u.get("value")) for u in (meta.get("urls") or []) if isinstance(u, dict) and u.get("value")]
        return CollaborationProfile(
            name=display_name,
            inspire_recid=recid or None,
            long_name=long_name or None,
            description=description,
            accelerator=str(acc) if acc else None,
            experiment=legacy_name or exp_val,
            urls=urls,
            sources=[
                SourceAttribution(
                    provider="inspire",
                    source_id=recid or display_name,
                    url=(
                        f"https://inspirehep.net/experiments/{recid}"
                        if recid
                        else "https://inspirehep.net/experiments"
                    ),
                    retrieved_at=retrieved_at,
                )
            ],
        )
