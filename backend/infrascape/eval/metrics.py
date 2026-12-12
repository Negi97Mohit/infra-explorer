"""Standard BEIR-compatible IR evaluation metrics and latency aggregations."""

from __future__ import annotations

import math


def recall_at_k(ranked_ids: list[str], relevance: dict[str, int], k: int) -> float:
    """Fraction of positive relevant documents appearing in the top-k results."""
    relevant = {doc_id for doc_id, grade in relevance.items() if grade > 0}
    if not relevant or k <= 0:
        return 0.0
    hits = len(relevant.intersection(ranked_ids[:k]))
    return hits / len(relevant)


def precision_at_k(ranked_ids: list[str], relevance: dict[str, int], k: int) -> float:
    """Fraction of top-k result slots containing positive relevant documents."""
    if k <= 0:
        return 0.0
    relevant = {doc_id for doc_id, grade in relevance.items() if grade > 0}
    hits = len(relevant.intersection(ranked_ids[:k]))
    return hits / k


def reciprocal_rank(
    ranked_ids: list[str],
    relevance: dict[str, int],
    *,
    k: int | None = None,
) -> float:
    """Reciprocal rank (1 / 1-based position) of the first relevant document."""
    relevant = {doc_id for doc_id, grade in relevance.items() if grade > 0}
    if not relevant:
        return 0.0
    window = ranked_ids[:k] if k is not None else ranked_ids
    for idx, doc_id in enumerate(window, start=1):
        if doc_id in relevant:
            return 1.0 / idx
    return 0.0


def ndcg_at_k(ranked_ids: list[str], relevance: dict[str, int], k: int) -> float:
    """Normalized Discounted Cumulative Gain at rank k using graded relevance labels."""
    if k <= 0:
        return 0.0
    ideal_grades = sorted((grade for grade in relevance.values() if grade > 0), reverse=True)[:k]
    if not ideal_grades:
        return 0.0

    def _dcg(grades: list[int]) -> float:
        return sum((2**g - 1) / math.log2(rank + 1) for rank, g in enumerate(grades, start=1) if g > 0)

    idcg = _dcg(ideal_grades)
    if idcg <= 0.0:
        return 0.0
    dcg = _dcg([max(0, relevance.get(doc_id, 0)) for doc_id in ranked_ids[:k]])
    return dcg / idcg


def evaluate_ranking(ranked_ids: list[str], relevance: dict[str, int]) -> dict[str, float]:
    """Compute Recall@5, Recall@10, Precision@5, MRR, and nDCG@10 for one query."""
    return {
        "recall_at_5": round(recall_at_k(ranked_ids, relevance, 5), 6),
        "recall_at_10": round(recall_at_k(ranked_ids, relevance, 10), 6),
        "precision_at_5": round(precision_at_k(ranked_ids, relevance, 5), 6),
        "mrr": round(reciprocal_rank(ranked_ids, relevance, k=10), 6),
        "ndcg_at_10": round(ndcg_at_k(ranked_ids, relevance, 10), 6),
    }


def percentile(values: list[float], p: float) -> float:
    """Compute linear-interpolated percentile over non-empty latencies."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * (p / 100.0)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(ordered[lo])
    frac = pos - lo
    return float(ordered[lo] + frac * (ordered[hi] - ordered[lo]))
