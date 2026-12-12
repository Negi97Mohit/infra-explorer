"""SQLite + sqlite-vec / NumPy persistent vector store with incremental updates."""

from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import structlog

from infrascape.db import Database
from infrascape.models import (
    Publication,
    RankedPublication,
    RetrievalScoreBreakdown,
    StoredEmbeddingModelInfo,
)
from infrascape.services.normalization import to_summary
from infrascape.services.retrieval.embeddings import (
    EmbeddingProvider,
    build_embedding_text,
    compute_embedding_content_hash,
)

logger = structlog.get_logger(__name__)


@dataclass
class EmbeddingSyncStats:
    corpus_size: int
    embedded_total: int
    newly_embedded: int
    skipped_unchanged: int
    missing_abstracts: int
    dimensions: int
    vector_backend: str
    latency_ms: int
    pending_unembedded: int = 0
    embedding_error: str | None = None


class SQLiteVectorStore:
    """Stores normalized float32 vectors in SQLite and serves KNN via sqlite-vec or NumPy."""

    def __init__(
        self,
        db: Database,
        encoder: EmbeddingProvider,
        *,
        vector_backend: str = "auto",
    ) -> None:
        self.db = db
        self.encoder = encoder
        self.vector_backend = vector_backend

    def active_backend_name(self) -> str:
        if self.vector_backend == "numpy":
            return "numpy-sqlite"
        if self.db.sqlite_vec_available:
            return "sqlite-vec"
        return "numpy-sqlite"

    def _ensure_vec_table(self, dimensions: int, *, model_changed: bool = False) -> bool:
        if self.vector_backend == "numpy" or not self.db.sqlite_vec_available or dimensions <= 0:
            return False
        with self.db.connection() as conn:
            try:
                if model_changed:
                    conn.execute("DROP TABLE IF EXISTS vec_publications")
                else:
                    # Check if existing vec_publications table has mismatched dimensions
                    row = conn.execute(
                        "SELECT sql FROM sqlite_master WHERE type='table' AND name='vec_publications'"
                    ).fetchone()
                    if row and row["sql"] and f"float[{dimensions}]" not in row["sql"]:
                        conn.execute("DROP TABLE IF EXISTS vec_publications")

                conn.execute(
                    f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_publications "
                    f"USING vec0(canonical_id TEXT PRIMARY KEY, embedding float[{dimensions}])"
                )
                conn.commit()
                return True
            except sqlite3.Error as exc:  # pragma: no cover - sqlite-vec defensive guard
                logger.warning("retrieval.sqlite_vec_table_failed", error=str(exc))
                return False

    def _sync_vec_table_from_embeddings(self, dimensions: int) -> None:
        if not self._ensure_vec_table(dimensions, model_changed=True):
            return
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT canonical_id, vector_blob
                FROM publication_embeddings
                WHERE model_name = ? AND model_version = ? AND dimensions = ?
                """,
                (self.encoder.model_name, self.encoder.model_version, dimensions),
            ).fetchall()
            for r in rows:
                conn.execute(
                    "INSERT OR REPLACE INTO vec_publications(canonical_id, embedding) VALUES (?, ?)",
                    (r["canonical_id"], r["vector_blob"]),
                )
            conn.commit()

    def get_embedding_summary(self) -> tuple[int, int | None, str | None, list[StoredEmbeddingModelInfo]]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT model_name, model_version, dimensions, COUNT(*) AS cnt, MAX(generated_at) AS latest
                FROM publication_embeddings
                GROUP BY model_name, model_version, dimensions
                ORDER BY latest DESC
                """
            ).fetchall()
        models = [
            StoredEmbeddingModelInfo(
                model_name=str(r["model_name"]),
                model_version=str(r["model_version"]),
                dimensions=int(r["dimensions"]),
                count=int(r["cnt"]),
            )
            for r in rows
        ]
        active_count = 0
        active_dim: int | None = self.encoder.dimensions
        last_at: str | None = None
        for r in rows:
            if (
                r["model_name"] == self.encoder.model_name
                and r["model_version"] == self.encoder.model_version
            ):
                active_count = int(r["cnt"])
                active_dim = int(r["dimensions"])
                last_at = str(r["latest"])
                break
        if last_at is None and rows:
            last_at = str(rows[0]["latest"])
        return active_count, active_dim, last_at, models

    async def sync_embeddings(
        self,
        publications: list[Publication],
        *,
        force_reembed: bool = False,
        max_to_embed: int | None = None,
    ) -> EmbeddingSyncStats:
        t0 = time.perf_counter()
        if not publications:
            active_cnt, active_dim, _, _ = self.get_embedding_summary()
            return EmbeddingSyncStats(
                corpus_size=0,
                embedded_total=active_cnt,
                newly_embedded=0,
                skipped_unchanged=0,
                missing_abstracts=0,
                dimensions=active_dim or 0,
                vector_backend=self.active_backend_name(),
                latency_ms=0,
            )

        with self.db.connection() as conn:
            existing_rows = conn.execute(
                "SELECT canonical_id, content_hash, model_name, model_version, dimensions "
                "FROM publication_embeddings"
            ).fetchall()

        existing_map = {
            str(r["canonical_id"]): (
                str(r["content_hash"]),
                str(r["model_name"]),
                str(r["model_version"]),
                int(r["dimensions"]),
            )
            for r in existing_rows
        }

        to_embed: list[tuple[Publication, str, str, bool]] = []
        skipped_unchanged = 0
        missing_abstracts = 0

        for pub in publications:
            text, abstract_present = build_embedding_text(pub)
            if not abstract_present:
                missing_abstracts += 1
            chash = compute_embedding_content_hash(
                pub,
                model_name=self.encoder.model_name,
                model_version=self.encoder.model_version,
            )
            prev = existing_map.get(pub.canonical_id)
            if (
                not force_reembed
                and prev is not None
                and prev[0] == chash
                and prev[1] == self.encoder.model_name
                and prev[2] == self.encoder.model_version
            ):
                skipped_unchanged += 1
                continue
            to_embed.append((pub, text, chash, abstract_present))

        newly_embedded = 0
        dims = self.encoder.dimensions or 0
        other_model_present = any(
            v[1] != self.encoder.model_name or v[2] != self.encoder.model_version
            for v in existing_map.values()
        )
        pending_unembedded = 0
        if max_to_embed is not None and len(to_embed) > max_to_embed:
            pending_unembedded = len(to_embed) - max_to_embed
            to_embed = to_embed[:max_to_embed]

        if to_embed:
            chunk_size = max(1, self.encoder.batch_size)
            vec_table_reset = False
            for start in range(0, len(to_embed), chunk_size):
                batch = to_embed[start : start + chunk_size]
                texts = [item[1] for item in batch]
                vectors = await self.encoder.encode_passages(texts)
                dims = (
                    int(vectors.shape[1])
                    if vectors.ndim == 2 and vectors.shape[0] > 0
                    else dims
                )
                now_iso = datetime.now(UTC).isoformat()

                with self.db.connection() as conn:
                    for idx, (pub, _text, chash, abstract_present) in enumerate(batch):
                        vec_bytes = np.asarray(vectors[idx], dtype=np.float32).tobytes()
                        conn.execute(
                            """
                            INSERT INTO publication_embeddings (
                                canonical_id, content_hash, model_name, model_version,
                                dimensions, abstract_present, vector_blob, generated_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(canonical_id) DO UPDATE SET
                                content_hash = excluded.content_hash,
                                model_name = excluded.model_name,
                                model_version = excluded.model_version,
                                dimensions = excluded.dimensions,
                                abstract_present = excluded.abstract_present,
                                vector_blob = excluded.vector_blob,
                                generated_at = excluded.generated_at
                            """,
                            (
                                pub.canonical_id,
                                chash,
                                self.encoder.model_name,
                                self.encoder.model_version,
                                dims,
                                1 if abstract_present else 0,
                                vec_bytes,
                                now_iso,
                            ),
                        )
                    conn.commit()
                newly_embedded += len(batch)

                if dims > 0:
                    if (other_model_present or force_reembed) and not vec_table_reset:
                        self._sync_vec_table_from_embeddings(dims)
                        vec_table_reset = True
                    elif self._ensure_vec_table(dims, model_changed=False):
                        with self.db.connection() as conn:
                            for idx, (pub, _text, _chash, _ap) in enumerate(batch):
                                vec_bytes = np.asarray(vectors[idx], dtype=np.float32).tobytes()
                                conn.execute(
                                    "INSERT OR REPLACE INTO vec_publications(canonical_id, embedding) "
                                    "VALUES (?, ?)",
                                    (pub.canonical_id, vec_bytes),
                                )
                            conn.commit()

        active_cnt, active_dim, _, _ = self.get_embedding_summary()
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return EmbeddingSyncStats(
            corpus_size=len(publications),
            embedded_total=active_cnt,
            newly_embedded=newly_embedded,
            skipped_unchanged=skipped_unchanged,
            missing_abstracts=missing_abstracts,
            dimensions=active_dim or dims,
            vector_backend=self.active_backend_name(),
            latency_ms=elapsed_ms,
            pending_unembedded=pending_unembedded,
        )

    def _query_sqlite_vec(
        self,
        query_blob: bytes,
        k: int,
    ) -> list[tuple[str, float]]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT canonical_id, distance
                FROM vec_publications
                WHERE embedding MATCH ?
                  AND k = ?
                """,
                (query_blob, k),
            ).fetchall()
        results: list[tuple[str, float]] = []
        for r in rows:
            dist = float(r["distance"])
            # vec0 uses L2 distance; for unit-normalized vectors: cos_sim = 1 - d^2 / 2
            cos_sim = max(-1.0, min(1.0, 1.0 - (dist * dist) / 2.0))
            results.append((str(r["canonical_id"]), cos_sim))
        return results

    async def search(
        self,
        publications: list[Publication],
        query: str,
        *,
        top_k: int | None = None,
        sync_missing: bool = True,
        max_to_embed: int | None = None,
    ) -> tuple[list[RankedPublication], EmbeddingSyncStats]:
        if sync_missing:
            stats = await self.sync_embeddings(
                publications,
                force_reembed=False,
                max_to_embed=max_to_embed,
            )
        else:
            active_cnt, active_dim, _, _ = self.get_embedding_summary()
            stats = EmbeddingSyncStats(
                corpus_size=len(publications),
                embedded_total=active_cnt,
                newly_embedded=0,
                skipped_unchanged=len(publications),
                missing_abstracts=sum(
                    1 for p in publications if not (p.abstract and p.abstract.strip())
                ),
                dimensions=active_dim or 0,
                vector_backend=self.active_backend_name(),
                latency_ms=0,
            )

        if not publications or not query.strip():
            return [], stats

        query_vec = await self.encoder.encode_query(query)
        dims = int(query_vec.shape[0])
        pub_by_id = {p.canonical_id: p for p in publications}

        # Use sqlite-vec directly when searching the full corpus; otherwise load filtered vectors
        scored_ids: list[tuple[str, float]] = []
        with self.db.connection() as conn:
            total_stored_row = conn.execute(
                "SELECT COUNT(*) AS c FROM publication_embeddings WHERE model_name = ? AND model_version = ?",
                (self.encoder.model_name, self.encoder.model_version),
            ).fetchone()
            total_stored = int(total_stored_row["c"]) if total_stored_row else 0

        limit = top_k if top_k is not None else len(publications)
        can_use_vec_direct = (
            self.vector_backend != "numpy"
            and self.db.sqlite_vec_available
            and total_stored > 0
            and len(publications) >= total_stored
        )

        if can_use_vec_direct:
            try:
                has_vec = False
                with self.db.connection() as conn:
                    tbl = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vec_publications'"
                    ).fetchone()
                    has_vec = tbl is not None
                if has_vec:
                    raw_vec_hits = self._query_sqlite_vec(
                        np.asarray(query_vec, dtype=np.float32).tobytes(),
                        max(1, min(limit, total_stored)),
                    )
                    scored_ids = [
                        (cid, sim) for cid, sim in raw_vec_hits if cid in pub_by_id
                    ]
            except sqlite3.Error as exc:  # pragma: no cover
                logger.warning("retrieval.sqlite_vec_query_fallback", error=str(exc))
                scored_ids = []

        if not scored_ids:
            # Filtered exact cosine similarity in NumPy over persisted float32 blobs
            candidate_ids = list(pub_by_id.keys())
            placeholders = ",".join("?" for _ in candidate_ids)
            with self.db.connection() as conn:
                rows = conn.execute(
                    f"""
                    SELECT canonical_id, vector_blob, dimensions, abstract_present
                    FROM publication_embeddings
                    WHERE model_name = ? AND model_version = ? AND canonical_id IN ({placeholders})
                    """,
                    [self.encoder.model_name, self.encoder.model_version, *candidate_ids],
                ).fetchall()

            valid_cids: list[str] = []
            vectors_list: list[np.ndarray] = []
            for r in rows:
                if int(r["dimensions"]) != dims:
                    continue
                vec = np.frombuffer(r["vector_blob"], dtype=np.float32)
                if vec.shape[0] != dims:
                    continue
                valid_cids.append(str(r["canonical_id"]))
                vectors_list.append(vec)

            if vectors_list:
                mat = np.vstack(vectors_list)
                sims = mat @ np.asarray(query_vec, dtype=np.float32)
                scored_ids = [
                    (valid_cids[i], float(sims[i]))
                    for i in range(len(valid_cids))
                    if not math.isnan(float(sims[i]))
                ]

        scored_ids.sort(
            key=lambda pair: (
                -pair[1],
                -(pub_by_id[pair[0]].citation_count or 0),
                pair[0],
            )
        )

        ranked: list[RankedPublication] = []
        for rank_idx, (cid, sim) in enumerate(scored_ids[:limit], start=1):
            pub = pub_by_id[cid]
            rounded = round(sim, 4)
            abstract_present = bool(pub.abstract and pub.abstract.strip())
            abs_note = (
                "title + abstract embedding"
                if abstract_present
                else "title-only embedding (abstract missing)"
            )
            ranked.append(
                RankedPublication(
                    publication=to_summary(pub),
                    rank=rank_idx,
                    score=rounded,
                    method="dense",
                    breakdown=RetrievalScoreBreakdown(
                        dense_score=rounded,
                        dense_rank=rank_idx,
                        explanation=(
                            f"Dense rank #{rank_idx} (cosine {rounded:.3f}) via "
                            f"{self.encoder.model_name} ({abs_note})"
                        ),
                        abstract_present=abstract_present,
                        embedding_model=self.encoder.model_name,
                    ),
                )
            )
        return ranked, stats
