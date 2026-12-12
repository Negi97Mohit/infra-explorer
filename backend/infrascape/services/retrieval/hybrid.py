"""Reciprocal Rank Fusion (RRF) combining BM25 and dense semantic retrieval."""

from __future__ import annotations

from infrascape.models import (
    RankedPublication,
    RetrievalScoreBreakdown,
)


class HybridRRFRetriever:
    """Combines BM25 lexical and dense vector rankings via Reciprocal Rank Fusion."""

    def __init__(self, *, default_k: int = 60) -> None:
        self.default_k = max(1, default_k)

    def fuse(
        self,
        bm25_results: list[RankedPublication],
        dense_results: list[RankedPublication],
        *,
        k: int | None = None,
        top_n: int | None = None,
    ) -> list[RankedPublication]:
        rrf_k = max(1, k or self.default_k)
        merged: dict[str, dict[str, object]] = {}

        for item in bm25_results:
            cid = item.publication.canonical_id
            entry = merged.setdefault(cid, {"publication": item.publication})
            entry["bm25"] = item

        for item in dense_results:
            cid = item.publication.canonical_id
            entry = merged.setdefault(cid, {"publication": item.publication})
            entry["dense"] = item

        scored: list[tuple[float, RankedPublication | None, RankedPublication | None, object]] = []
        for entry in merged.values():
            bm25_item: RankedPublication | None = entry.get("bm25")  # type: ignore[assignment]
            dense_item: RankedPublication | None = entry.get("dense")  # type: ignore[assignment]
            pub = entry["publication"]

            rrf_score = 0.0
            if bm25_item is not None:
                rrf_score += 1.0 / (rrf_k + bm25_item.rank)
            if dense_item is not None:
                rrf_score += 1.0 / (rrf_k + dense_item.rank)

            scored.append((rrf_score, bm25_item, dense_item, pub))

        scored.sort(
            key=lambda row: (
                -row[0],
                -((row[1].score if row[1] else 0.0) + (row[2].score if row[2] else 0.0)),
                row[3].canonical_id,  # type: ignore[attr-defined]
            )
        )

        limit = top_n if top_n is not None else len(scored)
        results: list[RankedPublication] = []
        for rank_idx, (rrf_score, bm25_item, dense_item, pub) in enumerate(
            scored[:limit], start=1
        ):
            rounded_rrf = round(rrf_score, 6)
            matched_terms = bm25_item.breakdown.matched_terms if bm25_item else []
            matched_fields = bm25_item.breakdown.matched_fields if bm25_item else []
            abstract_present = (
                dense_item.breakdown.abstract_present
                if dense_item is not None
                else (bm25_item.breakdown.abstract_present if bm25_item is not None else True)
            )
            emb_model = dense_item.breakdown.embedding_model if dense_item else None

            parts: list[str] = [f"RRF(k={rrf_k}) rank #{rank_idx} (score {rounded_rrf:.4f})"]
            if bm25_item is not None:
                parts.append(f"BM25 #{bm25_item.rank} ({bm25_item.score:.3f})")
            if dense_item is not None:
                parts.append(f"Dense #{dense_item.rank} (cos {dense_item.score:.3f})")
            if matched_terms:
                parts.append(f"terms: {', '.join(matched_terms[:4])}")

            results.append(
                RankedPublication(
                    publication=pub,  # type: ignore[arg-type]
                    rank=rank_idx,
                    score=rounded_rrf,
                    method="hybrid",
                    breakdown=RetrievalScoreBreakdown(
                        bm25_score=bm25_item.score if bm25_item else None,
                        bm25_rank=bm25_item.rank if bm25_item else None,
                        dense_score=dense_item.score if dense_item else None,
                        dense_rank=dense_item.rank if dense_item else None,
                        rrf_score=rounded_rrf,
                        rrf_rank=rank_idx,
                        matched_terms=matched_terms,
                        matched_fields=matched_fields,
                        explanation=" · ".join(parts),
                        abstract_present=abstract_present,
                        embedding_model=emb_model,
                    ),
                )
            )
        return results
