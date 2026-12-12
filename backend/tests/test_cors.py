"""Tests for FastAPI CORS configuration: allowed origins, disallowed origins, and preflight."""

from __future__ import annotations

import httpx
import pytest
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
    INSPIRE_LITERATURE_HIT,
    OPENALEX_WORK,
)


def _create_cors_test_app() -> tuple[object, Database]:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "inspirehep.net" in url:
            return httpx.Response(200, json={"hits": {"total": 1, "hits": [INSPIRE_LITERATURE_HIT]}})
        if "export.arxiv.org" in url:
            return httpx.Response(200, text=ARXIV_ATOM_XML)
        if "api.openalex.org" in url:
            return httpx.Response(200, json={"meta": {"count": 1}, "results": [OPENALEX_WORK]})
        if "api.crossref.org" in url:
            return httpx.Response(200, json={"message": {"total-results": 1, "items": [CROSSREF_WORK]}})
        return httpx.Response(404)

    settings = Settings(infrascape_env="test", infrascape_database_url="sqlite:///:memory:")
    db = Database("sqlite:///:memory:")
    db.initialize()
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    http = ProviderHttpClient(
        HttpResponseCache(db),
        client=mock_client,
        rate_limits={"inspire": 0.0, "arxiv": 0.0, "openalex": 0.0, "crossref": 0.0},
    )
    svc = LiteratureService(db=db, settings=settings, http_client=http)
    return create_app(settings=settings, literature_service=svc), db


@pytest.mark.parametrize("origin", ["http://localhost:8080", "http://127.0.0.1:8080"])
def test_allowed_origins_on_providers_status(origin: str) -> None:
    app, db = _create_cors_test_app()
    with TestClient(app) as client:
        res = client.get("/api/providers/status", headers={"Origin": origin})
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") == origin
        assert res.headers.get("access-control-allow-credentials") is None
    db.close()


@pytest.mark.parametrize("origin", ["http://localhost:8080", "http://127.0.0.1:8080"])
def test_options_preflight_allowed_origins_and_headers(origin: str) -> None:
    app, db = _create_cors_test_app()
    with TestClient(app) as client:
        preflight = client.options(
            "/api/providers/status",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Content-Type, Authorization",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == origin
        allow_methods = preflight.headers.get("access-control-allow-methods", "")
        for method in ("GET", "POST", "DELETE", "OPTIONS"):
            assert method in allow_methods
        allow_headers = preflight.headers.get("access-control-allow-headers", "").lower()
        assert "content-type" in allow_headers
        assert "authorization" in allow_headers
    db.close()


def test_disallowed_origin_rejected_and_wildcard_stripped() -> None:
    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        infrascape_cors_origins="*, http://localhost:8080/",
    )
    assert settings.cors_origins_list == ["http://localhost:8080"]
    assert settings.infrascape_cors_allow_credentials is False

    app, db = _create_cors_test_app()
    with TestClient(app) as client:
        disallowed_get = client.get(
            "/api/providers/status",
            headers={"Origin": "https://evil.example.com"},
        )
        assert disallowed_get.status_code == 200
        assert "access-control-allow-origin" not in disallowed_get.headers

        disallowed_preflight = client.options(
            "/api/providers/status",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert disallowed_preflight.status_code == 400
        assert "access-control-allow-origin" not in disallowed_preflight.headers
    db.close()
