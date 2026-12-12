"""Resilient async HTTP client with per-provider rate limiting, retries, and caching."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from infrascape.services.cache import HttpResponseCache, make_cache_key

logger = structlog.get_logger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class ProviderError(Exception):
    """Base error raised when an upstream scientific API fails."""

    def __init__(self, provider: str, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.message = message
        self.status_code = status_code


class ProviderTimeoutError(ProviderError):
    """Raised when an upstream scientific API times out after retries."""


class ProviderRateLimitError(ProviderError):
    """Raised when an upstream scientific API returns HTTP 429 after retries."""


class ProviderResponseError(ProviderError):
    """Raised on non-success HTTP status codes or malformed payloads."""


@dataclass(slots=True)
class HttpResult:
    body: str
    url: str
    status_code: int
    cached: bool
    latency_ms: int

    def json(self) -> Any:
        try:
            return json.loads(self.body)
        except json.JSONDecodeError as exc:
            raise ProviderResponseError("http", f"Malformed JSON payload: {exc}") from exc


class AsyncIntervalLimiter:
    """Enforces a minimum interval between requests to a given provider."""

    def __init__(self, min_interval_seconds: float) -> None:
        self.min_interval = max(0.0, min_interval_seconds)
        self._lock = asyncio.Lock()
        self._last_request_at: float | None = None

    async def acquire(self) -> None:
        if self.min_interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            if self._last_request_at is not None:
                elapsed = now - self._last_request_at
                wait = self.min_interval - elapsed
                if wait > 0:
                    await asyncio.sleep(wait)
            self._last_request_at = time.monotonic()


class ProviderHttpClient:
    """Shared async HTTP transport with caching, rate limiting, and retry/backoff."""

    def __init__(
        self,
        cache: HttpResponseCache,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.4,
        rate_limits: dict[str, float] | None = None,
        user_agent: str = "INFRASCAPE/0.2 (https://github.com/Negi97Mohit/infra-explorer)",
    ) -> None:
        self.cache = cache
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
            headers={"User-Agent": user_agent},
        )
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        default_limits = {
            "inspire": 0.25,
            "arxiv": 3.0,
            "openalex": 0.12,
            "crossref": 0.15,
        }
        merged_limits = {**default_limits, **(rate_limits or {})}
        self._limiters = {k: AsyncIntervalLimiter(v) for k, v in merged_limits.items()}

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _limiter_for(self, provider: str) -> AsyncIntervalLimiter:
        if provider not in self._limiters:
            self._limiters[provider] = AsyncIntervalLimiter(0.2)
        return self._limiters[provider]

    def _parse_retry_after(self, value: str | None, attempt: int) -> float:
        if value:
            try:
                return min(10.0, max(0.1, float(value)))
            except ValueError:
                pass
        return min(8.0, self.backoff_base_seconds * (2**attempt))

    async def get(
        self,
        provider: str,
        url: str,
        *,
        params: dict[str, str | int | float] | None = None,
        headers: dict[str, str] | None = None,
        ttl_seconds: int | None = None,
        bypass_cache: bool = False,
    ) -> HttpResult:
        cache_key = make_cache_key(provider, url, params)
        if not bypass_cache:
            hit = self.cache.get(cache_key)
            if hit is not None:
                logger.debug("http.cache_hit", provider=provider, url=url)
                return HttpResult(
                    body=hit.body,
                    url=hit.url,
                    status_code=hit.status_code,
                    cached=True,
                    latency_ms=0,
                )

        limiter = self._limiter_for(provider)
        started = time.perf_counter()
        last_error: ProviderError | None = None

        for attempt in range(self.max_retries + 1):
            await limiter.acquire()
            try:
                response = await self._client.get(url, params=params, headers=headers)
            except httpx.TimeoutException as exc:
                last_error = ProviderTimeoutError(
                    provider,
                    f"{provider} request timed out: {exc}",
                )
                logger.warning(
                    "http.timeout",
                    provider=provider,
                    url=url,
                    attempt=attempt,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_base_seconds * (2**attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = ProviderResponseError(
                    provider,
                    f"{provider} transport error: {exc}",
                )
                logger.warning(
                    "http.transport_error",
                    provider=provider,
                    url=url,
                    attempt=attempt,
                    error=str(exc),
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_base_seconds * (2**attempt))
                    continue
                raise last_error from exc

            if response.status_code in RETRYABLE_STATUS_CODES:
                msg = f"{provider} responded HTTP {response.status_code}"
                if response.status_code == 429:
                    last_error = ProviderRateLimitError(provider, msg, status_code=429)
                else:
                    last_error = ProviderResponseError(
                        provider, msg, status_code=response.status_code
                    )
                logger.warning(
                    "http.retryable_status",
                    provider=provider,
                    url=url,
                    status=response.status_code,
                    attempt=attempt,
                )
                if attempt < self.max_retries:
                    delay = self._parse_retry_after(
                        response.headers.get("Retry-After"), attempt
                    )
                    await asyncio.sleep(delay)
                    continue
                raise last_error

            if response.status_code >= 400:
                raise ProviderResponseError(
                    provider,
                    f"{provider} responded HTTP {response.status_code}",
                    status_code=response.status_code,
                )

            latency_ms = int((time.perf_counter() - started) * 1000)
            body = response.text
            sanitized_url = str(response.url)
            if "api_key=" in sanitized_url:
                sanitized_url = url
            self.cache.set(
                cache_key=cache_key,
                provider=provider,
                url=sanitized_url,
                status_code=response.status_code,
                body=body,
                ttl_seconds=ttl_seconds,
            )
            return HttpResult(
                body=body,
                url=sanitized_url,
                status_code=response.status_code,
                cached=False,
                latency_ms=latency_ms,
            )

        assert last_error is not None
        raise last_error
