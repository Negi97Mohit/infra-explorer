"""Tests for HTTP caching, TTL expiration, rate limiting, retries, and timeouts."""

from __future__ import annotations

import time

import httpx
import pytest

from infrascape.db import Database
from infrascape.providers.http import (
    AsyncIntervalLimiter,
    ProviderHttpClient,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from infrascape.services.cache import HttpResponseCache, make_cache_key


def _make_db() -> Database:
    db = Database("sqlite:///:memory:")
    db.initialize()
    return db


def test_cache_key_excludes_api_secrets_and_normalizes_params() -> None:
    k1 = make_cache_key("openalex", "https://api.openalex.org/works", {"q": "higgs", "api_key": "secret1"})
    k2 = make_cache_key("openalex", "https://api.openalex.org/works", {"api_key": "secret2", "q": "higgs"})
    assert k1 == k2


def test_http_cache_ttl_expiration() -> None:
    db = _make_db()
    cache = HttpResponseCache(db, default_ttl_seconds=60)
    cache.set("k1", "inspire", "https://inspirehep.net/api/literature", 200, '{"ok":true}', now=1000)
    assert cache.get("k1", now=1050) is not None
    assert cache.get("k1", now=1060) is None
    db.close()


@pytest.mark.asyncio
async def test_http_client_caches_response_and_hits_cache() -> None:
    db = _make_db()
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"hits": calls})

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    http = ProviderHttpClient(
        HttpResponseCache(db, default_ttl_seconds=3600),
        client=async_client,
        rate_limits={"inspire": 0.0},
    )
    first = await http.get("inspire", "https://inspirehep.net/api/literature", params={"q": "qcd"})
    second = await http.get("inspire", "https://inspirehep.net/api/literature", params={"q": "qcd"})

    assert calls == 1
    assert first.cached is False
    assert second.cached is True
    assert second.json() == {"hits": 1}
    await async_client.aclose()
    db.close()


@pytest.mark.asyncio
async def test_http_client_retries_429_and_raises_after_exhaustion() -> None:
    db = _make_db()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(429, headers={"Retry-After": "0.1"})
        return httpx.Response(200, json={"recovered": True})

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    http = ProviderHttpClient(
        HttpResponseCache(db),
        client=async_client,
        max_retries=2,
        backoff_base_seconds=0.01,
        rate_limits={"inspire": 0.0},
    )
    res = await http.get("inspire", "https://inspirehep.net/api/literature")
    assert res.json() == {"recovered": True}
    assert attempts == 3

    def always_429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "0.1"})

    async_client_429 = httpx.AsyncClient(transport=httpx.MockTransport(always_429))
    http_429 = ProviderHttpClient(
        HttpResponseCache(db),
        client=async_client_429,
        max_retries=1,
        backoff_base_seconds=0.01,
        rate_limits={"arxiv": 0.0},
    )
    with pytest.raises(ProviderRateLimitError):
        await http_429.get("arxiv", "https://export.arxiv.org/api/query", bypass_cache=True)

    await async_client.aclose()
    await async_client_429.aclose()
    db.close()


@pytest.mark.asyncio
async def test_http_client_timeout_and_non_retryable_404() -> None:
    db = _make_db()

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    c_timeout = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    http_timeout = ProviderHttpClient(
        HttpResponseCache(db),
        client=c_timeout,
        max_retries=1,
        backoff_base_seconds=0.01,
        rate_limits={"crossref": 0.0},
    )
    with pytest.raises(ProviderTimeoutError):
        await http_timeout.get("crossref", "https://api.crossref.org/works")

    def not_found_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Not Found")

    c_404 = httpx.AsyncClient(transport=httpx.MockTransport(not_found_handler))
    http_404 = ProviderHttpClient(
        HttpResponseCache(db),
        client=c_404,
        max_retries=2,
        rate_limits={"inspire": 0.0},
    )
    with pytest.raises(ProviderResponseError) as exc_info:
        await http_404.get("inspire", "https://inspirehep.net/api/literature/999999999")
    assert exc_info.value.status_code == 404

    await c_timeout.aclose()
    await c_404.aclose()
    db.close()


@pytest.mark.asyncio
async def test_async_interval_limiter_enforces_spacing() -> None:
    limiter = AsyncIntervalLimiter(0.08)
    t0 = time.monotonic()
    await limiter.acquire()
    await limiter.acquire()
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.065
