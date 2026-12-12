"""Lazy CPU cross-encoder reranking stage with graceful unavailability handling."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import structlog

from infrascape.models import (
    RankedPublication,
    RetrievalScoreBreakdown,
)
from infrascape.services.retrieval.embeddings import ModelUnavailableError

logger = structlog.get_logger(__name__)


@dataclass
class RerankOutcome:
    items: list[RankedPublication]
    applied: bool
    status: str  # "applied" | "unavailable" | "error" | "skipped"
    error: str | None = None


def _candidate_passage(item: RankedPublication) -> str:
    pub = item.publication
    parts = [pub.title.strip()]
    if pub.abstract and pub.abstract.strip():
        parts.append(pub.abstract.strip())
    elif pub.topics:
        parts.append("Topics: " + ", ".join(pub.topics[:6]))
    return "\n\n".join(parts)


class CrossEncoderReranker:
    """Lazy-loaded CPU CrossEncoder reranker over top-N hybrid candidates."""

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        *,
        allow_download: bool = True,
        default_top_n: int = 25,
        score_fn: Callable[[list[tuple[str, str]]], list[float]] | None = None,
    ) -> None:
        self.model_name = model_name
        self.allow_download = allow_download
        self.default_top_n = max(1, default_top_n)
        self._score_fn = score_fn
        self._model: Any = None
        self._lock = threading.Lock()
        self._load_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._score_fn is not None or self._model is not None

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def _ensure_model(self) -> Any:
        if self._score_fn is not None:
            return None
        if self._model is not None:
            return self._model

        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import CrossEncoder

                try:
                    model = CrossEncoder(
                        self.model_name,
                        device="cpu",
                        local_files_only=True,
                    )
                except OSError:
                    if not self.allow_download:
                        raise
                    model = CrossEncoder(
                        self.model_name,
                        device="cpu",
                        local_files_only=False,
                    )
                self._model = model
                self._load_error = None
                logger.info(
                    "retrieval.reranker_model_loaded",
                    model_name=self.model_name,
                    allow_download=self.allow_download,
                )
                return self._model
            except Exception as exc:
                self._load_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "retrieval.reranker_model_unavailable",
                    model_name=self.model_name,
                    error=self._load_error,
                )
                raise ModelUnavailableError(
                    f"Cross-encoder model '{self.model_name}' unavailable: {exc}"
                ) from exc

    def _predict_sync(self, pairs: list[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        if self._score_fn is not None:
            return [float(s) for s in self._score_fn(pairs)]
        model = self._ensure_model()
        raw = model.predict(pairs, show_progress_bar=False)
        return [float(s) for s in raw]

    async def rerank(
        self,
        candidates: list[RankedPublication],
        query: str,
        *,
        top_n: int | None = None,
    ) -> RerankOutcome:
        if not candidates or not query.strip():
            return RerankOutcome(items=[], applied=False, status="skipped")

        n = max(1, top_n or self.default_top_n)
        head = candidates[:n]
        tail = candidates[n:]
        pairs = [(query.strip(), _candidate_passage(item)) for item in head]

        try:
            scores = await asyncio.to_thread(self._predict_sync, pairs)
        except ModelUnavailableError as exc:
            # Never silently pretend reranking ran when model is unavailable.
            passthrough: list[RankedPublication] = []
            for idx, item in enumerate(candidates, start=1):
                bd = item.breakdown.model_copy(
                    update={
                        "reranker_model": self.model_name,
                        "explanation": (
                            f"{item.breakdown.explanation} · Reranker unavailable (hybrid fallback)"
                        ),
                    }
                )
                passthrough.append(
                    RankedPublication(
                        publication=item.publication,
                        rank=idx,
                        score=item.score,
                        method="reranked",
                        breakdown=bd,
                    )
                )
            return RerankOutcome(
                items=passthrough,
                applied=False,
                status="unavailable",
                error=str(exc),
            )
        except Exception as exc:
            logger.exception("retrieval.reranker_inference_failed", error=str(exc))
            return RerankOutcome(
                items=[
                    RankedPublication(
                        publication=item.publication,
                        rank=idx,
                        score=item.score,
                        method="reranked",
                        breakdown=item.breakdown.model_copy(
                            update={"reranker_model": self.model_name}
                        ),
                    )
                    for idx, item in enumerate(candidates, start=1)
                ],
                applied=False,
                status="error",
                error=f"{type(exc).__name__}: {exc}",
            )

        reranked_head = sorted(
            zip(scores, head, strict=True),
            key=lambda pair: (-pair[0], pair[1].rank, pair[1].publication.canonical_id),
        )

        out: list[RankedPublication] = []
        for rank_idx, (ce_score, item) in enumerate(reranked_head, start=1):
            rounded_ce = round(ce_score, 4)
            bd_prev = item.breakdown
            parts = [f"Cross-encoder #{rank_idx} (logit {rounded_ce:.3f})"]
            if bd_prev.rrf_rank is not None and bd_prev.rrf_score is not None:
                parts.append(f"from RRF #{bd_prev.rrf_rank} ({bd_prev.rrf_score:.4f})")
            if bd_prev.bm25_rank is not None:
                parts.append(f"BM25 #{bd_prev.bm25_rank}")
            if bd_prev.dense_rank is not None:
                parts.append(f"Dense #{bd_prev.dense_rank}")

            bd = RetrievalScoreBreakdown(
                bm25_score=bd_prev.bm25_score,
                bm25_rank=bd_prev.bm25_rank,
                dense_score=bd_prev.dense_score,
                dense_rank=bd_prev.dense_rank,
                rrf_score=bd_prev.rrf_score,
                rrf_rank=bd_prev.rrf_rank,
                rerank_score=rounded_ce,
                rerank_rank=rank_idx,
                matched_terms=bd_prev.matched_terms,
                matched_fields=bd_prev.matched_fields,
                explanation=" · ".join(parts),
                abstract_present=bd_prev.abstract_present,
                embedding_model=bd_prev.embedding_model,
                reranker_model=self.model_name,
            )
            out.append(
                RankedPublication(
                    publication=item.publication,
                    rank=rank_idx,
                    score=rounded_ce,
                    method="reranked",
                    breakdown=bd,
                )
            )

        offset = len(out)
        for idx, item in enumerate(tail, start=offset + 1):
            bd_prev = item.breakdown
            out.append(
                RankedPublication(
                    publication=item.publication,
                    rank=idx,
                    score=round(bd_prev.rrf_score or item.score, 6),
                    method="reranked",
                    breakdown=bd_prev.model_copy(
                        update={
                            "reranker_model": self.model_name,
                            "explanation": f"Outside top-{n} rerank cutoff · {bd_prev.explanation}",
                        }
                    ),
                )
            )

        return RerankOutcome(items=out, applied=True, status="applied")
