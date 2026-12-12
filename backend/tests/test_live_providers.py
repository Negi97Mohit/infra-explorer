"""Live integration tests against real public INSPIRE-HEP, arXiv, OpenAlex, and Crossref APIs."""

from __future__ import annotations

import pytest

from infrascape.config import Settings
from infrascape.db import Database
from infrascape.models import RetrievalSearchRequest, SearchFilters
from infrascape.services.literature import LiteratureService
from infrascape.services.retrieval.service import RetrievalService


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_scientific_providers_end_to_end() -> None:
    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        http_timeout_seconds=30.0,
        http_max_retries=1,
    )
    db = Database("sqlite:///:memory:")
    db.initialize()
    svc = LiteratureService(db=db, settings=settings)
    try:
        # 1. Health probe across all 4 real APIs
        checks = await svc.check_providers_health()
        by_provider = {c.provider: c for c in checks}
        for name in ("inspire", "arxiv", "openalex", "crossref"):
            assert by_provider[name].status == "healthy", (
                f"{name} failed live health check: {by_provider[name].error}"
            )

        # 2. Multi-source deduplicated search for Higgs ATLAS discovery paper
        search_res = await svc.search(
            SearchFilters(
                doi="10.1016/j.physletb.2012.08.020",
                page=1,
                page_size=5,
            )
        )
        assert len(search_res.items) >= 1
        top = search_res.items[0]
        assert top.inspire_recid == "1124337"
        assert "Higgs" in top.title
        assert len(top.sources) >= 2

        # 3. Full detail + references + citations
        detail = await svc.get_publication("inspire:1124337", enrich=True)
        assert detail.reference_count > 0
        assert detail.citation_count > 1000
        assert detail.arxiv_id == "1207.7214"

        cites = await svc.get_citations("inspire:1124337", page=1, page_size=5)
        assert cites.total > 1000
        assert len(cites.items) >= 1

        # 4. Live Higgs boson search: legacy hep-ph/* IDs must never truncate to "hep-ph"
        higgs_search = await svc.search(
            SearchFilters(q="Higgs boson", page=1, page_size=20)
        )
        assert len(higgs_search.items) >= 10
        for item in higgs_search.items:
            if item.arxiv_id is not None:
                assert item.arxiv_id != "hep-ph", (
                    f"Truncated legacy arXiv ID on {item.canonical_id}: {item.title}"
                )

        # 5. Live ATLAS collaboration experiment profile lookup
        atlas_profile, atlas_pubs = await svc.get_collaboration("ATLAS", page=1, page_size=3)
        assert atlas_profile.inspire_recid == "1108541"
        assert atlas_profile.accelerator == "LHC"
        assert atlas_profile.description
        assert len(atlas_profile.sources) >= 1
        assert atlas_pubs.total > 1000
    finally:
        await svc.aclose()
        db.close()


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_intelligent_retrieval_end_to_end() -> None:
    """Verify BM25, BAAI/bge-small-en-v1.5, RRF, and MiniLM cross-encoder on live INSPIRE papers."""
    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        http_timeout_seconds=30.0,
        http_max_retries=1,
        retrieval_allow_model_download=True,
        reranker_top_n=10,
    )
    db = Database("sqlite:///:memory:")
    db.initialize()
    lit = LiteratureService(db=db, settings=settings)
    ret = RetrievalService(db=db, settings=settings, literature=lit)
    try:
        # Hydrate real INSPIRE-HEP Higgs papers into SQLite
        cmp_res = await ret.compare_methods(
            RetrievalSearchRequest(
                q="Observation of a new particle Higgs boson ATLAS 125 GeV",
                hydrate_live=True,
                sources=["inspire"],
                page=1,
                page_size=5,
            )
        )
        assert cmp_res.corpus_size >= 5
        for method in ("bm25", "dense", "hybrid", "reranked"):
            res = cmp_res.results[method]
            assert len(res.items) >= 1, f"{method} returned 0 items"
            assert res.telemetry.status == "ok"
        assert cmp_res.results["reranked"].telemetry.reranker_applied is True
        assert cmp_res.results["reranked"].telemetry.reranker_status == "applied"
    finally:
        await lit.aclose()
        db.close()
