"""Integration tests for Milestone 2 FastAPI discovery endpoints with mocked HTTP transport."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from infrascape.config import Settings
from infrascape.db import Database
from infrascape.main import create_app
from infrascape.providers.http import ProviderHttpClient
from infrascape.services.cache import HttpResponseCache
from infrascape.services.literature import LiteratureService
from tests.fixtures_data import (
    ARXIV_ATOM_XML,
    CROSSREF_WORK,
    INSPIRE_AUTHOR_HIT,
    INSPIRE_EXPERIMENT_HIT,
    INSPIRE_INSTITUTION_HIT,
    INSPIRE_LITERATURE_HIT,
    OPENALEX_WORK,
)


def _build_test_app(*, fail_openalex: bool = False) -> tuple[object, Database, httpx.AsyncClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "inspirehep.net/api/literature/1124337" in url:
            return httpx.Response(200, json=INSPIRE_LITERATURE_HIT)
        if "inspirehep.net/api/literature" in url:
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_LITERATURE_HIT]}})
        if "inspirehep.net/api/authors/1010001" in url:
            return httpx.Response(200, json=INSPIRE_AUTHOR_HIT)
        if "inspirehep.net/api/authors" in url:
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_AUTHOR_HIT]}})
        if "inspirehep.net/api/institutions/902725" in url:
            return httpx.Response(200, json=INSPIRE_INSTITUTION_HIT)
        if "inspirehep.net/api/institutions" in url:
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_INSTITUTION_HIT]}})
        if "inspirehep.net/api/experiments" in url:
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_EXPERIMENT_HIT]}})
        if "export.arxiv.org" in url:
            return httpx.Response(200, text=ARXIV_ATOM_XML)
        if "api.openalex.org" in url:
            if fail_openalex:
                return httpx.Response(503, text="Service Unavailable")
            if "/works/" in url:
                return httpx.Response(200, json=OPENALEX_WORK)
            return httpx.Response(200, json={"meta": {"count": 1}, "results": [OPENALEX_WORK]})
        if "api.crossref.org" in url:
            if "/works/10." in url:
                return httpx.Response(200, json={"message": CROSSREF_WORK})
            return httpx.Response(200, json={"message": {"total-results": 1, "items": [CROSSREF_WORK]}})
        return httpx.Response(404, text="Not Found")

    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        http_max_retries=0,
    )
    db = Database("sqlite:///:memory:")
    db.initialize()
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    http = ProviderHttpClient(
        HttpResponseCache(db, default_ttl_seconds=3600),
        client=mock_client,
        max_retries=0,
        rate_limits={"inspire": 0.0, "arxiv": 0.0, "openalex": 0.0, "crossref": 0.0},
    )
    service = LiteratureService(db=db, settings=settings, http_client=http)
    app = create_app(settings=settings, literature_service=service)
    return app, db, mock_client


def test_search_detail_profiles_and_saved_flow() -> None:
    app, db, _mock_client = _build_test_app()
    with TestClient(app) as client:
        search_res = client.get("/api/search", params={"q": "Higgs ATLAS", "sort": "citations"})
        assert search_res.status_code == 200
        data = search_res.json()
        assert len(data["items"]) == 1
        assert data["deduplicated_count"] == 3
        assert data["items"][0]["canonical_id"] == "inspire:1124337"
        assert all(p["status"] == "ok" for p in data["providers"])

        detail_res = client.get("/api/publications/lookup", params={"id": "inspire:1124337"})
        assert detail_res.status_code == 200
        pub = detail_res.json()
        assert pub["doi"] == "10.1016/j.physletb.2012.08.020"
        assert len(pub["references"]) >= 1

        refs_res = client.get("/api/publications/references", params={"id": "inspire:1124337"})
        assert refs_res.status_code == 200
        assert refs_res.json()["total"] >= 1

        cites_res = client.get("/api/publications/citations", params={"id": "inspire:1124337"})
        assert cites_res.status_code == 200
        assert len(cites_res.json()["items"]) == 1

        rel_res = client.get("/api/publications/related", params={"id": "inspire:1124337"})
        assert rel_res.status_code == 200

        author_res = client.get("/api/authors/inspire:1010001")
        assert author_res.status_code == 200
        assert author_res.json()["inspire_bai"] == "G.Aad.1"

        author_pubs = client.get("/api/authors/inspire:1010001/publications")
        assert author_pubs.status_code == 200
        assert len(author_pubs.json()["items"]) == 1

        inst_res = client.get("/api/institutions/inspire:902725")
        assert inst_res.status_code == 200
        assert inst_res.json()["ror"] == "01ggx4157"

        collab_res = client.get("/api/collaborations/ATLAS")
        assert collab_res.status_code == 200
        collab_profile = collab_res.json()["profile"]
        assert collab_profile["inspire_recid"] == "1108541"
        assert collab_profile["accelerator"] == "LHC"
        assert collab_profile["long_name"] == "ATLAS"
        assert "Large Hadron Collider" in collab_profile["description"]
        assert len(collab_profile["sources"]) == 1

        save_res = client.post("/api/saved", json={"canonical_id": "inspire:1124337", "notes": "Key discovery paper"})
        assert save_res.status_code == 200
        saved_list = client.get("/api/saved").json()
        assert len(saved_list) == 1
        assert saved_list[0]["publication"]["inspire_recid"] == "1124337"

        history = client.get("/api/history").json()
        assert len(history) >= 1

        status_res = client.get("/api/providers/status")
        assert status_res.status_code == 200
        assert len(status_res.json()) == 4
    db.close()


def test_partial_provider_failure_never_hides_error_or_substitutes_mocks() -> None:
    app, db, _ = _build_test_app(fail_openalex=True)
    with TestClient(app) as client:
        res = client.get("/api/search", params={"q": "Higgs"})
        assert res.status_code == 200
        body = res.json()
        by_name = {p["provider"]: p for p in body["providers"]}
        assert by_name["openalex"]["status"] == "error"
        assert "503" in by_name["openalex"]["error"]
        assert by_name["inspire"]["status"] == "ok"
        assert len(body["items"]) == 1
    db.close()
