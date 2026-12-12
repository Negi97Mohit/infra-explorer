"""Shared metadata filtering helpers across retrieval stages."""

from __future__ import annotations

from infrascape.models import Publication, RetrievalSearchRequest


def matches_retrieval_filters(pub: Publication, req: RetrievalSearchRequest) -> bool:
    """Apply exact metadata filters uniformly across lexical, dense, hybrid, and reranked stages."""
    if req.year_from is not None and (
        pub.publication_year is None or pub.publication_year < req.year_from
    ):
        return False
    if req.year_to is not None and (
        pub.publication_year is None or pub.publication_year > req.year_to
    ):
        return False
    if req.min_citations is not None and pub.citation_count < req.min_citations:
        return False
    if req.document_type:
        needle = req.document_type.strip().lower()
        if not pub.document_type or needle not in pub.document_type.lower():
            return False
    if req.collaboration:
        needle = req.collaboration.strip().lower()
        if not any(needle in col.lower() for col in pub.collaborations):
            return False
    if req.author:
        needle = req.author.strip().lower()
        if not any(needle in a.name.lower() for a in pub.authors):
            return False
    if req.topic:
        needle = req.topic.strip().lower()
        topic_haystack = list(pub.topics)
        if pub.primary_category:
            topic_haystack.append(pub.primary_category)
        if not any(needle in t.lower() for t in topic_haystack):
            return False
    return True
