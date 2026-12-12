"""Unit tests for provider parsers, malformed payload handling, deduplication, and provenance."""

from __future__ import annotations

import httpx
import pytest

from infrascape.db import Database
from infrascape.models import SearchFilters
from infrascape.providers.arxiv import parse_arxiv_feed
from infrascape.providers.crossref import parse_crossref_work, strip_jats_xml
from infrascape.providers.http import ProviderHttpClient, ProviderResponseError
from infrascape.providers.inspire import (
    InspireClient,
    build_inspire_query,
    parse_inspire_literature_hit,
)
from infrascape.providers.openalex import (
    extract_arxiv_id_from_url,
    parse_openalex_work,
    reconstruct_abstract,
)
from infrascape.services.cache import HttpResponseCache
from infrascape.services.normalization import deduplicate_publications
from tests.fixtures_data import (
    ARXIV_ATOM_XML,
    CROSSREF_WORK,
    INSPIRE_EXPERIMENT_HIT,
    INSPIRE_LITERATURE_HIT,
    OPENALEX_WORK,
)


def test_parse_all_four_providers_and_deduplicate_with_provenance() -> None:
    now = "2026-12-11T12:00:00Z"
    p_inspire = parse_inspire_literature_hit(INSPIRE_LITERATURE_HIT, now)
    _, ax_list = parse_arxiv_feed(ARXIV_ATOM_XML, now)
    p_arxiv = ax_list[0]
    p_openalex = parse_openalex_work(OPENALEX_WORK, now)
    p_crossref = parse_crossref_work(CROSSREF_WORK, now)

    merged_list = deduplicate_publications([p_inspire, p_arxiv, p_openalex, p_crossref])
    assert len(merged_list) == 1
    merged = merged_list[0]

    assert merged.canonical_id == "inspire:1124337"
    assert merged.inspire_recid == "1124337"
    assert merged.arxiv_id == "1207.7214"
    assert merged.doi == "10.1016/j.physletb.2012.08.020"
    assert merged.openalex_id == "W2125849102"
    assert {s.provider for s in merged.sources} == {"inspire", "arxiv", "openalex", "crossref"}

    # Citations differ across INSPIRE (15200), Crossref (15980), OpenAlex (16120) -> preserved as conflict
    assert merged.citation_count == 16120
    conflict_fields = {c.field for c in merged.conflicts}
    assert "citation_count" in conflict_fields

    prov_fields = {fp.field: fp for fp in merged.field_provenance}
    assert prov_fields["title"].selected_from == "inspire"
    assert prov_fields["journal"].selected_from == "crossref"
    assert len(prov_fields["abstract"].candidates) == 4
    assert len(merged.references) >= 2


def test_fallback_title_year_author_deduplication() -> None:
    now = "2026-12-11T12:00:00Z"
    p1 = parse_inspire_literature_hit(
        {
            "id": "5001",
            "metadata": {
                "titles": [{"title": "Lattice QCD Calculations of Muon g-2"}],
                "authors": [{"full_name": "Borsanyi, Szabolcs"}],
                "earliest_date": "2021-04-07",
            },
        },
        now,
    )
    p2 = parse_openalex_work(
        {
            "id": "https://openalex.org/W999999",
            "display_name": "Lattice QCD Calculations of Muon g-2",
            "publication_year": 2021,
            "authorships": [{"author": {"display_name": "Szabolcs Borsanyi"}}],
        },
        now,
    )
    merged = deduplicate_publications([p1, p2])
    assert len(merged) == 1
    assert any("inferred title+year+author" in note for note in merged[0].deduplication_notes)


def test_reconstruct_abstract_and_strip_jats() -> None:
    text = reconstruct_abstract({"Quantum": [0], "chromodynamics": [1], "at": [2], "NLO": [3]})
    assert text == "Quantum chromodynamics at NLO"
    assert reconstruct_abstract(None) is None
    assert strip_jats_xml("<jats:p>Higgs &amp; <jats:italic>top</jats:italic></jats:p>") == "Higgs & top"


def test_malformed_arxiv_xml_raises_provider_error() -> None:
    with pytest.raises(ProviderResponseError):
        parse_arxiv_feed("<feed><unclosed></feed>", "2026-12-11T12:00:00Z")


def test_build_inspire_query_syntax() -> None:
    q = build_inspire_query(
        SearchFilters(
            q="Higgs",
            author="Ellis, John",
            collaboration="ATLAS",
            year_from=2012,
            year_to=2024,
            min_citations=50,
        )
    )
    assert "Higgs" in q
    assert 'a "Ellis, John"' in q
    assert "cn ATLAS" in q
    assert "de 2012->2024" in q
    assert "citedby:count >= 50" in q


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://arxiv.org/abs/hep-ph/0208209", ("hep-ph/0208209", None)),
        ("http://export.arxiv.org/pdf/hep-th/9905221v2.pdf", ("hep-th/9905221", "v2")),
        ("https://arxiv.org/abs/hep-ph%2F0208209v1", ("hep-ph/0208209", "v1")),
        ("https://arxiv.org/abs/math.GT/0309123", ("math.gt/0309123", None)),
        ("https://arxiv.org/abs/1207.7214", ("1207.7214", None)),
        ("https://arxiv.org/abs/2401.12345v3/", ("2401.12345", "v3")),
        ("https://arxiv.org/pdf/2401.12345.pdf?download=1", ("2401.12345", None)),
        ("https://arxiv.org/abs/", (None, None)),
        ("https://arxiv.org/abs/hep-ph", (None, None)),
        ("https://arxiv.org/abs/not-an-arxiv-id", (None, None)),
        ("https://example.org/abs/1207.7214", (None, None)),
        (None, (None, None)),
    ],
)
def test_openalex_extract_arxiv_id_variants(
    url: str | None, expected: tuple[str | None, str | None]
) -> None:
    assert extract_arxiv_id_from_url(url) == expected


def test_distinct_legacy_hep_ph_openalex_records_are_not_merged() -> None:
    now = "2026-12-11T18:00:00Z"
    legacy_papers = [
        ("W1001", "Higgs Boson Theory and Phenomenology", "https://arxiv.org/abs/hep-ph/0208209"),
        ("W1002", "SUSY Higgs Signals at Colliders", "https://arxiv.org/abs/hep-ph/0401123v1"),
        ("W1003", "Two-Loop QCD Corrections to Higgs Decay", "https://arxiv.org/abs/hep-ph%2F0509001"),
    ]
    parsed = [
        parse_openalex_work(
            {
                "id": f"https://openalex.org/{wid}",
                "display_name": title,
                "publication_year": 2004,
                "locations": [{"landing_page_url": url}],
            },
            now,
        )
        for wid, title, url in legacy_papers
    ]
    assert [p.arxiv_id for p in parsed] == [
        "hep-ph/0208209",
        "hep-ph/0401123",
        "hep-ph/0509001",
    ]
    assert parsed[1].arxiv_version == "v1"

    deduped = deduplicate_publications(parsed)
    assert len(deduped) == 3
    assert {p.arxiv_id for p in deduped} == {"hep-ph/0208209", "hep-ph/0401123", "hep-ph/0509001"}


@pytest.mark.asyncio
async def test_inspire_experiment_lookup_parses_real_schema_and_handles_missing() -> None:
    queries_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        queries_seen.append(q)
        if q == "experiment.short_name:ATLAS":
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_EXPERIMENT_HIT]}})
        if q == "experiment.short_name:MINIMAL":
            return httpx.Response(
                200,
                json={
                    "hits": {
                        "total": 1,
                        "hits": [{"id": "999000", "metadata": {"control_number": 999000}}],
                    }
                },
            )
        return httpx.Response(200, json={"hits": {"total": 0, "hits": []}})

    db = Database("sqlite:///:memory:")
    db.initialize()
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    http = ProviderHttpClient(HttpResponseCache(db), client=mock_client, rate_limits={"inspire": 0.0})
    client = InspireClient(http)

    atlas = await client.get_experiment("ATLAS")
    assert atlas is not None
    assert atlas.name == "ATLAS"
    assert atlas.inspire_recid == "1108541"
    assert atlas.long_name == "ATLAS"
    assert atlas.accelerator == "LHC"
    assert atlas.experiment == "CERN-LHC-ATLAS"
    assert atlas.description and "Large Hadron Collider" in atlas.description
    assert atlas.urls == ["https://atlas.cern"]
    assert atlas.sources[0].source_id == "1108541"
    assert queries_seen[0] == "experiment.short_name:ATLAS"

    minimal = await client.get_experiment("MINIMAL")
    assert minimal is not None
    assert minimal.inspire_recid == "999000"
    assert minimal.description is None
    assert minimal.accelerator is None
    assert minimal.long_name is None

    missing = await client.get_experiment("NONEXISTENT_EXP_XYZ")
    assert missing is None

    await mock_client.aclose()
    db.close()
