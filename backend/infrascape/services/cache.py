"""SQLite-backed HTTP response cache and entity store helpers."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from urllib.parse import urlencode

from infrascape.db import Database


@dataclass(slots=True)
class CacheEntry:
    cache_key: str
    provider: str
    url: str
    status_code: int
    body: str
    fetched_at: int
    ttl_seconds: int


def make_cache_key(
    provider: str,
    url: str,
    params: dict[str, str | int | float] | None = None,
) -> str:
    """Build deterministic cache key excluding secret credentials."""
    clean_params = {
        k: v
        for k, v in sorted((params or {}).items())
        if k.lower() not in {"api_key", "apikey", "token"}
    }
    query_str = urlencode(clean_params)
    raw = f"{provider}|{url}|{query_str}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class HttpResponseCache:
    """Reads and writes upstream HTTP payloads in SQLite with TTL enforcement."""

    def __init__(self, db: Database, default_ttl_seconds: int = 3600) -> None:
        self.db = db
        self.default_ttl_seconds = default_ttl_seconds

    def get(self, cache_key: str, *, now: int | None = None) -> CacheEntry | None:
        current = int(time.time()) if now is None else now
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT cache_key, provider, url, status_code, payload_json, fetched_at, ttl_seconds
                FROM http_cache
                WHERE cache_key = ?
                """,
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        if int(row["fetched_at"]) + int(row["ttl_seconds"]) <= current:
            return None
        payload = json.loads(row["payload_json"])
        return CacheEntry(
            cache_key=str(row["cache_key"]),
            provider=str(row["provider"]),
            url=str(row["url"]),
            status_code=int(row["status_code"]),
            body=str(payload["body"]),
            fetched_at=int(row["fetched_at"]),
            ttl_seconds=int(row["ttl_seconds"]),
        )

    def set(
        self,
        cache_key: str,
        provider: str,
        url: str,
        status_code: int,
        body: str,
        ttl_seconds: int | None = None,
        *,
        now: int | None = None,
    ) -> None:
        ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0:
            return
        fetched_at = int(time.time()) if now is None else now
        payload_json = json.dumps({"body": body})
        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO http_cache (
                    cache_key, provider, url, status_code, payload_json, fetched_at, ttl_seconds
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    status_code = excluded.status_code,
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at,
                    ttl_seconds = excluded.ttl_seconds
                """,
                (cache_key, provider, url, status_code, payload_json, fetched_at, ttl),
            )
            conn.commit()
