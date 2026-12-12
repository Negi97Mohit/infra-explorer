"""Unit and API tests for Milestone 3 intelligent scientific retrieval and evaluation metrics."""

from __future__ import annotations

import hashlib
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from infrascape.config import Settings
from infrascape.db import Database
from infrascape.eval.metrics import (
    evaluate_ranking,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from infrascape.main import create_app
from infrascape.models import AuthorRef, Publication, RetrievalSearchRequest, SourceAttribution
from infrascape.services.retrieval.bm25 import BM25Retriever
from infrascape.services.retrieval.embeddings import EmbeddingProvider, ModelUnavailableError
from infrascape.services.retrieval.hybrid import HybridRRFRetriever
from infrascape.services.retrieval.reranker import CrossEncoderReranker
from infrascape.services.retrieval.service import RetrievalService
from infrascape.services.retrieval.tokenizer import (
    parse_query_terms_and_phrases,
    tokenize_scientific,
)


def _make_pub(
    canonical_id: str,
    title: str,
    abstract: str | None,
    *,
    year: int = 2024,
    citations: int = 10,
    collaborations: list[str] | None = None,
    authors: list[str] | None = None,
    topics: list[str] | None = None,
    doi: str | None = None,
    arxiv_id: str | None = None,
    inspire_recid: str | None = None,
    document_type: str = "article",
) -> Publication:
    return Publication(
        canonical_id=canonical_id,
        inspire_recid=inspire_recid,
        arxiv_id=arxiv_id,
        doi=doi,
        title=title,
        abstract=abstract,
        authors=[AuthorRef(name=a) for a in (authors or ["Doe, Jane"])],
        collaborations=collaborations or [],
        publication_year=year,
        document_type=document_type,
        citation_count=citations,
        topics=topics or ["Experiment-HEP"],
        sources=[
            SourceAttribution(
                provider="inspire",
                source_id=inspire_recid or canonical_id,
                url=f"https://inspirehep.net/api/literature/{inspire_recid or canonical_id}",
                retrieved_at="2026-12-11T00:00:00Z",
            )
        ],
    )


def _sample_corpus() -> list[Publication]:
    return [
        _make_pub(
            "inspire:1124337",
            "Observation of a new particle in the search for the Standard Model Higgs boson with the ATLAS detector at the LHC",
            "A search for the Standard Model Higgs boson in proton-proton collisions at sqrt(s)=7 TeV and 8 TeV in H -> ZZ* -> 4l and diphoton channels reports an excess near 125 GeV.",
            year=2012,
            citations=15000,
            collaborations=["ATLAS"],
            arxiv_id="1207.7214",
            doi="10.1016/j.physletb.2012.08.020",
            inspire_recid="1124337",
            topics=["Experiment-HEP", "Higgs"],
        ),
        _make_pub(
            "inspire:400001",
            "Graph neural networks for charged particle track reconstruction at the HL-LHC",
            "Geometric deep learning and message passing architectures reconstruct curved particle trajectories inside silicon pixel trackers using b-tagging and edge classification.",
            year=2023,
            citations=140,
            collaborations=["ATLAS"],
            authors=["Ferreira, Lucas", "Smith, Alan"],
            arxiv_id="hep-ph/0208209",
            topics=["Instrumentation", "Machine Learning"],
        ),
        _make_pub(
            "inspire:400002",
            "Lattice quantum chromodynamics determinations of strong coupling alpha_s",
            "Precision non-perturbative QCD calculations on Euclidean spacetime lattices constrain the running strong coupling constant and quark masses.",
            year=2022,
            citations=320,
            authors=["Kronfeld, Andreas"],
            topics=["Lattice", "Phenomenology-HEP"],
        ),
        _make_pub(
            "inspire:400003",
            "Jet substructure and heavy-flavor identification via attention transformers",
            "Self-attention point cloud classifiers tag boosted bottom and charm jets at hadron colliders.",
            year=2024,
            citations=65,
            collaborations=["CMS"],
            authors=["Chen, Wei"],
            topics=["Machine Learning", "Experiment-HEP"],
        ),
        _make_pub(
            "inspire:400004",
            "Calibration note for ATLAS silicon strip module thermal cycling",
            None,
            year=2021,
            citations=2,
            collaborations=["ATLAS"],
            topics=["Instrumentation"],
            document_type="note",
        ),
    ]


def _deterministic_encoder_fn(texts: list[str]) -> np.ndarray:
    """Concept-aware deterministic float32 encoder for isolated, network-free tests."""
    concepts = [
        ("higgs", "boson", "125", "atlas", "zz", "diphoton"),
        ("graph", "neural", "track", "trajectory", "silicon", "reconstruction", "geometric"),
        ("lattice", "chromodynamics", "qcd", "quark", "strong"),
        ("jet", "attention", "transformer", "flavor", "tagging", "b-tagging"),
        ("calibration", "thermal", "strip", "module"),
    ]
    rows: list[np.ndarray] = []
    for txt in texts:
        low = txt.lower()
        vec = np.zeros(12, dtype=np.float32)
        for idx, group in enumerate(concepts):
            vec[idx] = float(sum(low.count(term) for term in group))
        # Deterministic hashed residual features for smooth tie-breaking across queries
        digest = hashlib.sha256(low.encode("utf-8")).digest()
        for j in range(5, 12):
            vec[j] = (digest[j] / 255.0) * 0.1
        rows.append(vec)
    return np.vstack(rows)


def _seed_db(corpus: list[Publication]) -> tuple[Database, Settings]:
    db = Database("sqlite:///:memory:")
    db.initialize()
    with db.connection() as conn:
        for pub in corpus:
            conn.execute(
                """
                INSERT INTO publications (
                    canonical_id, inspire_recid, arxiv_id, doi, openalex_id,
                    title, abstract, publication_year, publication_date,
                    document_type, citation_count, record_json, provenance_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    "[]",
                ),
            )
        conn.commit()
    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        retrieval_allow_model_download=False,
        embedding_batch_size=2,
        rrf_k=60,
        reranker_top_n=3,
    )
    return db, settings


def test_scientific_tokenizer_and_phrase_extraction() -> None:
    toks = tokenize_scientific(
        "Search for $H \\to ZZ^* \\to 4\\ell$ with b-tagging on hep-ph/0208209 and 10.1016/j.physletb.2012.08.020"
    )
    assert "b-tagging" in toks
    assert "btagging" in toks
    assert "hep-ph/0208209" in toks
    assert "10.1016/j.physletb.2012.08.020" in toks
    assert "zz" in toks

    terms, phrases, _ = parse_query_terms_and_phrases('"quantum chromodynamics" QCD')
    assert phrases == ["quantum chromodynamics"]
    assert "qcd" in terms
    assert "quantum" in terms
    assert "chromodynamics" in terms


def test_bm25_phrase_ranking_filtering_and_provenance() -> None:
    corpus = _sample_corpus()
    retriever = BM25Retriever()

    hits = retriever.search(corpus, '"quantum chromodynamics"')
    assert len(hits) == 1
    assert hits[0].publication.canonical_id == "inspire:400002"
    assert hits[0].method == "bm25"
    assert hits[0].breakdown.bm25_score == hits[0].score
    assert "title" in hits[0].breakdown.matched_fields
    assert hits[0].publication.sources[0].provider == "inspire"

    # Legacy arXiv ID search matches via identifier tokens
    id_hits = retriever.search(corpus, "hep-ph/0208209")
    assert len(id_hits) == 1
    assert id_hits[0].publication.canonical_id == "inspire:400001"


@pytest.mark.asyncio
async def test_incremental_embedding_persistence_and_model_change_regeneration() -> None:
    corpus = _sample_corpus()
    db, settings = _seed_db(corpus)
    calls: list[int] = []

    def counting_encoder(texts: list[str]) -> np.ndarray:
        calls.append(len(texts))
        return _deterministic_encoder_fn(texts)

    encoder_v1 = EmbeddingProvider(
        "test/bge-small",
        batch_size=2,
        model_version="1.0",
        encoder_fn=counting_encoder,
    )
    svc = RetrievalService(db, settings, encoder=encoder_v1)

    res1 = await svc.search_semantic(RetrievalSearchRequest(q="curved particle trajectories silicon"))
    assert res1.telemetry.corpus_size == 5
    assert res1.telemetry.embedded_count == 5
    assert res1.telemetry.newly_embedded_count == 5
    assert res1.items[0].publication.canonical_id == "inspire:400001"
    # Missing-abstract publication handled gracefully without error
    assert any(
        item.publication.canonical_id == "inspire:400004"
        and item.breakdown.abstract_present is False
        for item in res1.items
    )
    calls.clear()

    # Second query without document modifications must NOT re-embed passages
    res2 = await svc.search_semantic(RetrievalSearchRequest(q="strong coupling quarks"))
    assert res2.telemetry.newly_embedded_count == 0
    assert calls == [1]  # only query encoding ran
    assert res2.items[0].publication.canonical_id == "inspire:400002"

    # Switching model version triggers clean regeneration
    encoder_v2 = EmbeddingProvider(
        "test/bge-small",
        batch_size=2,
        model_version="2.0",
        encoder_fn=counting_encoder,
    )
    svc_v2 = RetrievalService(db, settings, encoder=encoder_v2)
    res3 = await svc_v2.search_semantic(RetrievalSearchRequest(q="higgs boson"))
    assert res3.telemetry.newly_embedded_count == 5
    caps = svc_v2.capabilities()
    assert caps.models_stored[0].model_version == "2.0"
    assert caps.models_stored[0].dimensions == 12
    db.close()


def test_rrf_score_formula_and_deduplication() -> None:
    corpus = _sample_corpus()
    bm25_hits = BM25Retriever().search(corpus, "neural particle track")
    # Build synthetic dense results reusing two docs cleanly
    pub0 = bm25_hits[0]
    pub1 = bm25_hits[1] if len(bm25_hits) > 1 else pub0
    dense_hits = [
        pub1.model_copy(
            update={
                "rank": 1,
                "score": 0.91,
                "method": "dense",
                "breakdown": pub1.breakdown.model_copy(update={"dense_score": 0.91, "dense_rank": 1}),
            }
        ),
        pub0.model_copy(
            update={
                "rank": 2,
                "score": 0.85,
                "method": "dense",
                "breakdown": pub0.breakdown.model_copy(update={"dense_score": 0.85, "dense_rank": 2}),
            }
        ),
    ]

    rrf = HybridRRFRetriever(default_k=60).fuse(bm25_hits, dense_hits, k=60)
    canonical_ids = [item.publication.canonical_id for item in rrf]
    assert len(canonical_ids) == len(set(canonical_ids))

    # Top doc appears at BM25 rank 1 and Dense rank 2 => 1/61 + 1/62
    expected = round((1.0 / 61.0) + (1.0 / 62.0), 6)
    first = next(item for item in rrf if item.publication.canonical_id == pub0.publication.canonical_id)
    assert first.breakdown.rrf_score == pytest.approx(expected, abs=1e-6)
    assert first.breakdown.bm25_rank == 1
    assert first.breakdown.dense_rank == 2


@pytest.mark.asyncio
async def test_reranker_preserves_scores_and_reports_unavailable_model_honestly() -> None:
    corpus = _sample_corpus()
    db, settings = _seed_db(corpus)
    encoder = EmbeddingProvider("test/bge-small", encoder_fn=_deterministic_encoder_fn)

    def fake_ce_scores(pairs: list[tuple[str, str]]) -> list[float]:
        return [5.0 if "attention point cloud" in text.lower() else 1.0 for _, text in pairs]

    reranker_ok = CrossEncoderReranker(
        "test/ce",
        allow_download=False,
        default_top_n=3,
        score_fn=fake_ce_scores,
    )
    svc_ok = RetrievalService(db, settings, encoder=encoder, reranker=reranker_ok)
    res_ok = await svc_ok.search_reranked(
        RetrievalSearchRequest(q="jet flavor tagging particle physics")
    )
    assert res_ok.telemetry.reranker_applied is True
    assert res_ok.telemetry.reranker_status == "applied"
    assert res_ok.items[0].publication.canonical_id == "inspire:400003"
    assert res_ok.items[0].breakdown.rerank_score == 5.0
    assert res_ok.items[0].breakdown.rrf_score is not None

    # Now test unavailable cross-encoder (non-existent local model with download disabled)
    reranker_missing = CrossEncoderReranker(
        "nonexistent/missing-model-xyz",
        allow_download=False,
        default_top_n=3,
    )
    svc_missing = RetrievalService(db, settings, encoder=encoder, reranker=reranker_missing)
    res_missing = await svc_missing.search_reranked(
        RetrievalSearchRequest(q="jet flavor tagging particle physics")
    )
    assert res_missing.telemetry.reranker_applied is False
    assert res_missing.telemetry.reranker_status == "unavailable"
    assert res_missing.telemetry.reranker_error is not None
    assert res_missing.telemetry.status == "degraded"
    assert len(res_missing.items) > 0

    # Also test unavailable embedding model degrades gracefully in hybrid & flags unavailable in semantic
    class FailingEncoder(EmbeddingProvider):
        async def encode_passages(self, texts: list[str]) -> np.ndarray:
            raise ModelUnavailableError("offline test mode")

        async def encode_query(self, query: str) -> np.ndarray:
            raise ModelUnavailableError("offline test mode")

    svc_no_emb = RetrievalService(
        db,
        settings,
        encoder=FailingEncoder("missing/emb", allow_download=False),
        reranker=reranker_ok,
    )
    sem_fail = await svc_no_emb.search_semantic(RetrievalSearchRequest(q="higgs"))
    assert sem_fail.telemetry.status == "unavailable"
    assert sem_fail.items == []
    hyb_fallback = await svc_no_emb.search_hybrid(RetrievalSearchRequest(q="higgs boson"))
    assert hyb_fallback.telemetry.status == "degraded"
    assert len(hyb_fallback.items) >= 1
    assert hyb_fallback.items[0].publication.canonical_id == "inspire:1124337"
    db.close()


def test_retrieval_fastapi_endpoints_validation_filters_and_timeout() -> None:
    corpus = _sample_corpus()
    db, settings = _seed_db(corpus)
    encoder = EmbeddingProvider("test/bge-small", encoder_fn=_deterministic_encoder_fn)
    reranker = CrossEncoderReranker(
        "test/ce",
        score_fn=lambda pairs: [float(len(pairs) - i) for i in range(len(pairs))],
    )
    svc = RetrievalService(db, settings, encoder=encoder, reranker=reranker)
    app = create_app(settings, retrieval_service=svc)

    with TestClient(app) as client:
        caps = client.get("/api/search/capabilities")
        assert caps.status_code == 200
        caps_json = caps.json()
        assert caps_json["corpus_size"] == 5
        assert caps_json["publications_with_abstract"] == 4
        assert caps_json["embedding_model"] == "test/bge-small"

        # Validation error on empty whitespace query & invalid year range
        bad_q = client.post("/api/search/lexical", json={"q": "   "})
        assert bad_q.status_code == 422
        bad_yr = client.post("/api/search/hybrid", json={"q": "higgs", "year_from": 2025, "year_to": 2020})
        assert bad_yr.status_code == 422

        # Sync index incrementally
        idx_res = client.post("/api/search/index", json={})
        assert idx_res.status_code == 200
        assert idx_res.json()["newly_embedded"] == 5

        # Filters + pagination across lexical/semantic/hybrid/reranked/compare
        lex = client.post(
            "/api/search/lexical",
            json={"q": "Higgs boson", "collaboration": "ATLAS", "year_from": 2010, "page": 1, "page_size": 2},
        )
        assert lex.status_code == 200
        assert lex.json()["method"] == "bm25"
        assert lex.json()["items"][0]["publication"]["canonical_id"] == "inspire:1124337"

        cmp_res = client.post("/api/search/compare", json={"q": "particle track silicon", "page_size": 3})
        assert cmp_res.status_code == 200
        body = cmp_res.json()
        assert set(body["results"].keys()) == {"bm25", "dense", "hybrid", "reranked"}
        assert body["results"]["reranked"]["telemetry"]["reranker_applied"] is True

        # Timeout guard returns 504
        def slow_encode(texts: list[str]) -> np.ndarray:
            time.sleep(1.5)
            return _deterministic_encoder_fn(texts)

        slow_settings = settings.model_copy(update={"retrieval_timeout_seconds": 1.0})
        slow_svc = RetrievalService(
            db,
            slow_settings,
            encoder=EmbeddingProvider("slow/emb", encoder_fn=slow_encode),
            reranker=reranker,
        )
        slow_app = create_app(slow_settings, retrieval_service=slow_svc)
        with TestClient(slow_app) as slow_client:
            t_res = slow_client.post("/api/search/semantic", json={"q": "higgs"})
            assert t_res.status_code == 504
    db.close()


def test_retrieval_evaluation_metrics() -> None:
    ranked = ["d2", "d1", "d4", "d3", "d5", "d6"]
    rel = {"d1": 2, "d3": 1, "d9": 2}
    assert recall_at_k(ranked, rel, 5) == pytest.approx(2.0 / 3.0)
    assert recall_at_k(ranked, rel, 10) == pytest.approx(2.0 / 3.0)
    assert precision_at_k(ranked, rel, 5) == pytest.approx(2.0 / 5.0)
    assert reciprocal_rank(ranked, rel) == pytest.approx(0.5)
    ndcg = ndcg_at_k(ranked, rel, 10)
    assert 0.0 < ndcg < 1.0

    summary = evaluate_ranking(ranked, rel)
    assert set(summary.keys()) == {"recall_at_5", "recall_at_10", "precision_at_5", "mrr", "ndcg_at_10"}
    assert percentile([10.0, 20.0, 30.0, 40.0], 50.0) == pytest.approx(25.0)
    assert percentile([10.0, 20.0, 30.0, 40.0], 95.0) == pytest.approx(38.5)


def test_evaluation_endpoint_handles_not_executed_state(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import infrascape.routers.evaluation as eval_router

    monkeypatch.setattr(eval_router, "DEFAULT_RESULTS_DIR", tmp_path / "empty_results")
    monkeypatch.setattr(eval_router, "DEFAULT_DATASETS_DIR", tmp_path / "empty_datasets")
    settings = Settings(infrascape_env="test", infrascape_database_url="sqlite:///:memory:")
    app = create_app(settings)
    with TestClient(app) as client:
        res = client.get("/api/evaluation/retrieval")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "NOT_EXECUTED"
        assert body["summary"] is None


@pytest.mark.asyncio
async def test_inline_embed_limit_caps_search_backfill_and_surfaces_warning() -> None:
    corpus = _sample_corpus()
    db, settings = _seed_db(corpus)
    limited_settings = settings.model_copy(update={"inline_embed_limit": 2})
    encoder = EmbeddingProvider("test/bge-small", encoder_fn=_deterministic_encoder_fn)
    svc = RetrievalService(db, limited_settings, encoder=encoder)

    res = await svc.search_semantic(RetrievalSearchRequest(q="Higgs boson"))
    assert res.telemetry.newly_embedded_count == 2
    assert res.telemetry.pending_unembedded_count == 3
    assert any("still await POST /api/search/index" in w for w in res.telemetry.warnings)
    # Full index sync completes the remaining 3 without error
    sync_out = await svc.vector_store.sync_embeddings(corpus)
    assert sync_out.newly_embedded == 3
    assert sync_out.embedded_total == 5
    db.close()

