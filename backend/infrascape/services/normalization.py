"""Cross-provider publication deduplication, normalization, and provenance merge."""

from __future__ import annotations

import re
from collections import defaultdict

from infrascape.models import (
    AuthorRef,
    FieldConflict,
    FieldProvenance,
    InstitutionRef,
    ProvenanceCandidate,
    ProviderName,
    Publication,
    PublicationSummary,
    ReferenceItem,
    SourceAttribution,
)

PROVIDER_PRECEDENCE: dict[str, list[ProviderName]] = {
    "title": ["inspire", "arxiv", "crossref", "openalex"],
    "abstract": ["inspire", "arxiv", "openalex", "crossref"],
    "publication_date": ["crossref", "inspire", "openalex", "arxiv"],
    "journal": ["crossref", "inspire", "openalex", "arxiv"],
    "document_type": ["inspire", "crossref", "openalex", "arxiv"],
    "pdf_url": ["arxiv", "inspire", "openalex", "crossref"],
}


def normalize_title_key(title: str) -> str:
    """Reduce a title to an alphanumeric comparison key for fallback deduplication."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def _first_author_surname(pub: Publication) -> str:
    if not pub.authors:
        return ""
    name = pub.authors[0].name.strip().lower()
    if "," in name:
        return name.split(",", 1)[0].strip()
    parts = name.split()
    return parts[-1] if parts else ""


def _identity_tokens(pub: Publication) -> list[str]:
    tokens: list[str] = []
    if pub.doi:
        tokens.append(f"doi:{pub.doi.lower()}")
    if pub.arxiv_id:
        base_arxiv = re.sub(r"v\d+$", "", pub.arxiv_id.strip(), flags=re.IGNORECASE)
        tokens.append(f"arxiv:{base_arxiv.lower()}")
    if pub.inspire_recid:
        tokens.append(f"inspire:{pub.inspire_recid}")
    if pub.openalex_id:
        tokens.append(f"openalex:{pub.openalex_id}")
    return tokens


def _canonical_id_for(
    *,
    inspire_recid: str | None,
    arxiv_id: str | None,
    doi: str | None,
    openalex_id: str | None,
    fallback: str,
) -> str:
    if inspire_recid:
        return f"inspire:{inspire_recid}"
    if arxiv_id:
        return f"arxiv:{arxiv_id}"
    if doi:
        return f"doi:{doi}"
    if openalex_id:
        return f"openalex:{openalex_id}"
    return fallback


def _merge_authors(group: list[Publication]) -> list[AuthorRef]:
    order: list[ProviderName] = ["inspire", "arxiv", "crossref", "openalex"]
    ordered = sorted(
        group,
        key=lambda p: order.index(p.sources[0].provider) if p.sources else 99,
    )
    primary = next((p.authors for p in ordered if p.authors), [])
    if not primary:
        return []

    # Build lookup by normalized author name or ORCID from secondary records
    extra_by_orcid: dict[str, AuthorRef] = {}
    extra_by_surname: dict[str, AuthorRef] = {}
    for pub in ordered[1:]:
        for a in pub.authors:
            if a.orcid:
                extra_by_orcid.setdefault(a.orcid, a)
            surname = a.name.split(",")[0].split()[-1].lower() if a.name else ""
            if surname:
                extra_by_surname.setdefault(surname, a)

    merged: list[AuthorRef] = []
    for a in primary:
        match = (
            extra_by_orcid.get(a.orcid or "")
            or extra_by_surname.get(
                a.name.split(",")[0].split()[-1].lower() if a.name else ""
            )
        )
        if match is None:
            merged.append(a)
            continue
        merged_affs = list(dict.fromkeys([*a.affiliations, *match.affiliations]))
        inst_seen: dict[str, InstitutionRef] = {}
        for inst in [*a.institutions, *match.institutions]:
            inst_seen.setdefault(inst.name.lower(), inst)
        merged.append(
            AuthorRef(
                name=a.name,
                author_id=a.author_id or match.author_id,
                inspire_bai=a.inspire_bai or match.inspire_bai,
                inspire_recid=a.inspire_recid or match.inspire_recid,
                orcid=a.orcid or match.orcid,
                openalex_id=a.openalex_id or match.openalex_id,
                affiliations=merged_affs,
                institutions=list(inst_seen.values()),
            )
        )
    return merged


def _merge_references(group: list[Publication]) -> list[ReferenceItem]:
    order: list[ProviderName] = ["inspire", "crossref", "openalex", "arxiv"]
    ordered = sorted(
        group,
        key=lambda p: order.index(p.sources[0].provider) if p.sources else 99,
    )
    seen: set[str] = set()
    merged: list[ReferenceItem] = []
    for pub in ordered:
        for ref in pub.references:
            key = (
                ref.canonical_id
                or (f"doi:{ref.doi}" if ref.doi else None)
                or (f"arxiv:{ref.arxiv_id}" if ref.arxiv_id else None)
                or (f"title:{normalize_title_key(ref.title)}" if ref.title else None)
                or ref.raw_label
            )
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            merged.append(ref)
    return merged


def merge_publication_group(
    group: list[Publication], *, inferred_match: bool = False
) -> Publication:
    """Combine duplicate provider records into one non-destructive Publication."""
    if len(group) == 1 and not inferred_match:
        pub = group[0]
        if not pub.field_provenance and pub.sources:
            src = pub.sources[0]
            prov_fields: list[FieldProvenance] = []
            for fname, val in (
                ("title", pub.title),
                ("abstract", pub.abstract),
                ("publication_date", pub.publication_date),
                ("journal", pub.journal),
                ("citation_count", str(pub.citation_count)),
                ("pdf_url", pub.pdf_url),
            ):
                if val:
                    prov_fields.append(
                        FieldProvenance(
                            field=fname,
                            selected_from=src.provider,
                            candidates=[
                                ProvenanceCandidate(
                                    provider=src.provider,
                                    source_id=src.source_id,
                                    url=src.url,
                                    value=str(val)[:300],
                                )
                            ],
                        )
                    )
            return pub.model_copy(update={"field_provenance": prov_fields})
        return pub

    by_provider: dict[ProviderName, Publication] = {}
    all_sources: list[SourceAttribution] = []
    seen_sources: set[tuple[str, str]] = set()
    for pub in group:
        for src in pub.sources:
            by_provider.setdefault(src.provider, pub)
            key = (src.provider, src.source_id)
            if key not in seen_sources:
                seen_sources.add(key)
                all_sources.append(src)

    def pick_field(field: str, getter) -> tuple[str | None, FieldProvenance | None]:
        candidates: list[ProvenanceCandidate] = []
        for p in group:
            if not p.sources:
                continue
            val = getter(p)
            if val is not None and str(val).strip() != "":
                src = p.sources[0]
                candidates.append(
                    ProvenanceCandidate(
                        provider=src.provider,
                        source_id=src.source_id,
                        url=src.url,
                        value=str(val).strip()[:400],
                    )
                )
        if not candidates:
            return None, None
        precedence = PROVIDER_PRECEDENCE.get(field, ["inspire", "arxiv", "openalex", "crossref"])
        chosen = next(
            (c for prov in precedence for c in candidates if c.provider == prov),
            candidates[0],
        )
        # If abstract from chosen is short and another provider has a richer abstract, prefer richer
        if field == "abstract" and len(chosen.value) < 60:
            longest = max(candidates, key=lambda c: len(c.value))
            if len(longest.value) > len(chosen.value):
                chosen = longest
        return chosen.value, FieldProvenance(
            field=field,
            selected_from=chosen.provider,
            candidates=candidates,
        )

    field_provenance: list[FieldProvenance] = []
    conflicts: list[FieldConflict] = []

    title_val, title_prov = pick_field("title", lambda p: p.title)
    if title_prov:
        field_provenance.append(title_prov)

    abstract_val, abstract_prov = pick_field("abstract", lambda p: p.abstract)
    if abstract_prov:
        field_provenance.append(abstract_prov)

    pub_date_val, pub_date_prov = pick_field("publication_date", lambda p: p.publication_date)
    if pub_date_prov:
        field_provenance.append(pub_date_prov)

    journal_val, journal_prov = pick_field("journal", lambda p: p.journal)
    if journal_prov:
        field_provenance.append(journal_prov)

    doc_type_val, doc_type_prov = pick_field("document_type", lambda p: p.document_type)
    if doc_type_prov:
        field_provenance.append(doc_type_prov)

    pdf_val, pdf_prov = pick_field("pdf_url", lambda p: p.pdf_url)
    if pdf_prov:
        field_provenance.append(pdf_prov)

    # Citation provenance & disagreement surfacing (e.g., INSPIRE vs OpenAlex counts)
    citation_candidates: list[ProvenanceCandidate] = []
    for p in group:
        if p.sources:
            src = p.sources[0]
            citation_candidates.append(
                ProvenanceCandidate(
                    provider=src.provider,
                    source_id=src.source_id,
                    url=src.url,
                    value=str(p.citation_count),
                )
            )
    citation_winner = max(group, key=lambda p: p.citation_count)
    if citation_candidates:
        winner_provider = citation_winner.sources[0].provider if citation_winner.sources else "inspire"
        field_provenance.append(
            FieldProvenance(
                field="citation_count",
                selected_from=winner_provider,
                candidates=citation_candidates,
            )
        )
        distinct_counts = {int(c.value) for c in citation_candidates if int(c.value) > 0}
        if len(distinct_counts) > 1:
            conflicts.append(
                FieldConflict(
                    field="citation_count",
                    values=citation_candidates,
                    resolution="Retained highest observed count while preserving per-catalogue citation counts in provenance.",
                )
            )

    inspire_recid = next((p.inspire_recid for p in group if p.inspire_recid), None)
    arxiv_id = next((p.arxiv_id for p in group if p.arxiv_id), None)
    arxiv_ver = next((p.arxiv_version for p in group if p.arxiv_version), None)
    doi = next((p.doi for p in group if p.doi), None)
    openalex_id = next((p.openalex_id for p in group if p.openalex_id), None)

    pub_years = [p.publication_year for p in group if p.publication_year is not None]
    pub_year = pub_years[0] if pub_years else None
    if len(set(pub_years)) > 1:
        year_cands = [
            ProvenanceCandidate(
                provider=p.sources[0].provider,
                source_id=p.sources[0].source_id,
                url=p.sources[0].url,
                value=str(p.publication_year),
            )
            for p in group
            if p.publication_year is not None and p.sources
        ]
        conflicts.append(
            FieldConflict(
                field="publication_year",
                values=year_cands,
                resolution="Retained earliest/primary publication year; preprint vs journal publication dates may differ.",
            )
        )

    collaborations = list(dict.fromkeys(c for p in group for c in p.collaborations))
    topics = list(dict.fromkeys(t for p in group for t in p.topics))
    urls = list(dict.fromkeys(u for p in group for u in p.urls))
    inst_map: dict[str, InstitutionRef] = {}
    for p in group:
        for inst in p.institutions:
            inst_map.setdefault(inst.name.lower(), inst)

    merged_refs = _merge_references(group)
    ref_count = max([p.reference_count for p in group] + [len(merged_refs)])

    notes = []
    if len(all_sources) > 1:
        notes.append(
            f"Deduplicated across {', '.join(s.provider for s in all_sources)}"
            + (" (inferred title+year+author match)" if inferred_match else " (identifier match)")
        )

    return Publication(
        canonical_id=_canonical_id_for(
            inspire_recid=inspire_recid,
            arxiv_id=arxiv_id,
            doi=doi,
            openalex_id=openalex_id,
            fallback=group[0].canonical_id,
        ),
        inspire_recid=inspire_recid,
        arxiv_id=arxiv_id,
        arxiv_version=arxiv_ver,
        doi=doi,
        openalex_id=openalex_id,
        title=title_val or group[0].title,
        abstract=abstract_val,
        authors=_merge_authors(group),
        collaborations=collaborations,
        institutions=list(inst_map.values()),
        publication_year=pub_year,
        publication_date=pub_date_val,
        document_type=doc_type_val,
        journal=journal_val,
        volume=next((p.volume for p in group if p.volume), None),
        pages=next((p.pages for p in group if p.pages), None),
        publisher=next((p.publisher for p in group if p.publisher), None),
        citation_count=citation_winner.citation_count,
        citation_count_without_self_citations=next(
            (
                p.citation_count_without_self_citations
                for p in group
                if p.citation_count_without_self_citations is not None
            ),
            None,
        ),
        reference_count=ref_count,
        references=merged_refs,
        topics=topics[:20],
        primary_category=next((p.primary_category for p in group if p.primary_category), None),
        open_access=any(p.open_access for p in group),
        pdf_url=pdf_val,
        urls=urls,
        sources=all_sources,
        field_provenance=field_provenance,
        conflicts=conflicts,
        deduplication_notes=notes,
    )


def deduplicate_publications(records: list[Publication]) -> list[Publication]:
    """Deduplicate heterogeneous Publication records using Union-Find on strong IDs + fallback."""
    n = len(records)
    if n == 0:
        return []

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    token_owner: dict[str, int] = {}
    fallback_owner: dict[tuple[str, int | None, str], int] = {}
    inferred_groups: set[int] = set()

    for idx, pub in enumerate(records):
        tokens = _identity_tokens(pub)
        for tok in tokens:
            if tok in token_owner:
                union(idx, token_owner[tok])
            else:
                token_owner[tok] = idx

    # Secondary fuzzy fallback when no strong identifier overlap linked the group
    for idx, pub in enumerate(records):
        tkey = normalize_title_key(pub.title)
        surname = _first_author_surname(pub)
        if not tkey or not surname:
            continue
        fkey = (tkey, pub.publication_year, surname)
        if fkey in fallback_owner:
            other = fallback_owner[fkey]
            if find(idx) != find(other):
                union(idx, other)
                inferred_groups.add(find(idx))
        else:
            fallback_owner[fkey] = idx

    buckets: dict[int, list[Publication]] = defaultdict(list)
    for idx, pub in enumerate(records):
        buckets[find(idx)].append(pub)

    merged: list[Publication] = []
    for root, group in buckets.items():
        merged.append(
            merge_publication_group(group, inferred_match=(root in inferred_groups))
        )
    return merged


def to_summary(pub: Publication) -> PublicationSummary:
    """Convert full Publication to lightweight PublicationSummary for lists."""
    return PublicationSummary(
        canonical_id=pub.canonical_id,
        inspire_recid=pub.inspire_recid,
        arxiv_id=pub.arxiv_id,
        doi=pub.doi,
        openalex_id=pub.openalex_id,
        title=pub.title,
        abstract=pub.abstract,
        authors=pub.authors[:12],
        collaborations=pub.collaborations,
        publication_year=pub.publication_year,
        publication_date=pub.publication_date,
        document_type=pub.document_type,
        journal=pub.journal,
        citation_count=pub.citation_count,
        topics=pub.topics[:8],
        open_access=pub.open_access,
        pdf_url=pub.pdf_url,
        sources=pub.sources,
    )
