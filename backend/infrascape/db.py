"""Lightweight SQLite persistence and schema migration manager."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_V1_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS http_cache (
    cache_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    url TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    fetched_at INTEGER NOT NULL,
    ttl_seconds INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    canonical_id TEXT PRIMARY KEY,
    inspire_recid TEXT,
    arxiv_id TEXT,
    doi TEXT,
    openalex_id TEXT,
    title TEXT NOT NULL,
    abstract TEXT,
    publication_year INTEGER,
    publication_date TEXT,
    document_type TEXT,
    citation_count INTEGER NOT NULL DEFAULT 0,
    record_json TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_publications_doi ON publications(doi);
CREATE INDEX IF NOT EXISTS idx_publications_arxiv ON publications(arxiv_id);
CREATE INDEX IF NOT EXISTS idx_publications_inspire ON publications(inspire_recid);
CREATE INDEX IF NOT EXISTS idx_publications_year ON publications(publication_year);

CREATE TABLE IF NOT EXISTS saved_publications (
    canonical_id TEXT PRIMARY KEY,
    notes TEXT DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    saved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL,
    search_mode TEXT NOT NULL,
    filters_json TEXT NOT NULL DEFAULT '{}',
    result_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

SCHEMA_V2_SQL = """
CREATE INDEX IF NOT EXISTS idx_publications_openalex ON publications(openalex_id);
CREATE INDEX IF NOT EXISTS idx_http_cache_provider ON http_cache(provider);

CREATE TABLE IF NOT EXISTS authors (
    author_id TEXT PRIMARY KEY,
    inspire_bai TEXT,
    inspire_recid TEXT,
    orcid TEXT,
    openalex_id TEXT,
    name TEXT NOT NULL,
    record_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS institutions (
    institution_id TEXT PRIMARY KEY,
    inspire_recid TEXT,
    ror TEXT,
    openalex_id TEXT,
    name TEXT NOT NULL,
    record_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS collaborations (
    name_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    record_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

SCHEMA_V3_SQL = """
CREATE TABLE IF NOT EXISTS publication_embeddings (
    canonical_id TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    abstract_present INTEGER NOT NULL DEFAULT 1,
    vector_blob BLOB NOT NULL,
    generated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_embeddings_model
    ON publication_embeddings(model_name, model_version, dimensions);
"""


def _try_load_sqlite_vec(conn: sqlite3.Connection) -> tuple[bool, str | None]:
    """Load sqlite-vec extension onto an open connection if installed and permitted."""
    try:
        import sqlite_vec  # type: ignore[import-not-found]
    except ImportError:
        return False, None
    if not hasattr(conn, "enable_load_extension"):
        return False, None
    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        row = conn.execute("SELECT vec_version() AS v").fetchone()
        return True, str(row["v"]) if row else "loaded"
    except sqlite3.Error:
        return False, None


class Database:
    """Manages SQLite connections and deterministic schema migrations."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        if not database_url.startswith("sqlite:///"):
            raise ValueError(
                f"Unsupported database URL '{database_url}'. Expected sqlite:/// URL."
            )
        raw_path = database_url[len("sqlite:///") :]
        self._is_memory = raw_path == ":memory:"
        self._path = None if self._is_memory else Path(raw_path)
        self._memory_conn: sqlite3.Connection | None = None
        self.sqlite_vec_available: bool = False
        self.sqlite_vec_version: str | None = None

    def initialize(self) -> None:
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.executescript(SCHEMA_V1_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                (1,),
            )
            conn.executescript(SCHEMA_V2_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                (2,),
            )
            conn.executescript(SCHEMA_V3_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                (3,),
            )
            vec_ok, vec_ver = _try_load_sqlite_vec(conn)
            self.sqlite_vec_available = vec_ok
            self.sqlite_vec_version = vec_ver
            conn.commit()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        if self._is_memory:
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._memory_conn.row_factory = sqlite3.Row
                vec_ok, vec_ver = _try_load_sqlite_vec(self._memory_conn)
                self.sqlite_vec_available = vec_ok
                self.sqlite_vec_version = vec_ver
            yield self._memory_conn
            return

        assert self._path is not None
        conn = sqlite3.connect(self._path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        if self.sqlite_vec_available:
            _try_load_sqlite_vec(conn)
        try:
            yield conn
        finally:
            conn.close()

    def health_check(self) -> tuple[bool, str | None]:
        try:
            with self.connection() as conn:
                row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
                version = row["v"] if row else 0
                return True, f"schema_v{version}"
        except sqlite3.Error as exc:  # pragma: no cover - defensive
            return False, str(exc)

    def count_cache_entries(self, provider: str | None = None) -> int:
        with self.connection() as conn:
            if provider:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM http_cache WHERE provider = ?",
                    (provider,),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS c FROM http_cache").fetchone()
            return int(row["c"]) if row else 0

    def record_search_history(
        self,
        query: str,
        search_mode: str,
        filters: dict[str, object],
        result_count: int,
    ) -> None:
        if not query.strip():
            return
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO search_history (query, search_mode, filters_json, result_count)
                VALUES (?, ?, ?, ?)
                """,
                (query.strip(), search_mode, json.dumps(filters), result_count),
            )
            conn.commit()

    def close(self) -> None:
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None
