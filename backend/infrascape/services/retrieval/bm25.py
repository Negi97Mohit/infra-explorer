"""BM25 lexical retrieval over normalized scientific publications."""

from __future__ import annotations

import math
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from infrascape.models import (
    Publication,
    RankedPublication,
    RetrievalScoreBreakdown,
)
from infrascape.services.normalization import to_summary
from infrascape.services.retrieval.tokenizer import (
    normalized_phrase_haystack,
    parse_query_terms_and_phrases,
    tokenize_scientific,
)


@dataclass
class _IndexedDoc:
    publication: Publication
    weighted_tokens: list[str]
    field_tokens: dict[str, set[str]]
    phrase_haystack: str
    title_haystack: str


def _build_indexed_doc(pub: Publication) -> _IndexedDoc:
    title_tokens = tokenize_scientific(pub.title)
    abstract_tokens = tokenize_scientific(pub.abstract or "")
    # Cap indexed author strings to 60 entries to keep 3,000-author LHC papers sub-10ms
    author_tokens = tokenize_scientific(" ".join(a.name for a in pub.authors[:60]))
    collab_tokens = tokenize_scientific(" ".join(pub.collaborations))
    topic_tokens = tokenize_scientific(
        " ".join([*pub.topics, *( [pub.primary_category] if pub.primary_category else [] )])
    )
    id_parts = [
        pub.canonical_id,
        pub.inspire_recid or "",
        pub.arxiv_id or "",
        pub.doi or "",
        pub.openalex_id or "",
        pub.journal or "",
    ]
    ident_tokens = tokenize_scientific(" ".join(id_parts), remove_stopwords=False)

    # Field weighting: titles 3x, authors/collaborations/topics/identifiers 2x, abstract 1x
    weighted = (
        title_tokens * 3
        + ident_tokens * 2
        + collab_tokens * 2
        + topic_tokens * 2
        + author_tokens * 2
        + abstract_tokens
    )
    if not weighted:
        weighted = ["_empty"]

    field_tokens: dict[str, set[str]] = {
        "title": set(title_tokens),
        "abstract": set(abstract_tokens),
        "authors": set(author_tokens),
        "collaborations": set(collab_tokens),
        "topics": set(topic_tokens),
        "identifiers": set(ident_tokens),
    }

    combined_text = " ".join(
        [
            pub.title,
            pub.abstract or "",
            " ".join(pub.collaborations),
            " ".join(pub.topics),
            " ".join(a.name for a in pub.authors[:60]),
            " ".join(p for p in id_parts if p),
        ]
    )
    return _IndexedDoc(
        publication=pub,
        weighted_tokens=weighted,
        field_tokens=field_tokens,
        phrase_haystack=normalized_phrase_haystack(combined_text),
        title_haystack=normalized_phrase_haystack(pub.title),
    )


class BM25Retriever:
    """In-process BM25Okapi lexical retriever with scientific tokenization & phrase boosts."""

    def __init__(self) -> None:
        self._doc_cache: dict[tuple[str, str, int, int], _IndexedDoc] = {}

    def _get_indexed_doc(self, pub: Publication) -> _IndexedDoc:
        key = (
            pub.canonical_id,
            pub.title,
            len(pub.abstract or ""),
            len(pub.authors),
        )
        cached = self._doc_cache.get(key)
        if cached is not None:
            return cached
        doc = _build_indexed_doc(pub)
        if len(self._doc_cache) > 4096:
            self._doc_cache.clear()
        self._doc_cache[key] = doc
        return doc

    def search(
        self,
        publications: list[Publication],
        query: str,
        *,
        top_k: int | None = None,
    ) -> list[RankedPublication]:
        if not publications or not query.strip():
            return []

        terms, phrases, _ = parse_query_terms_and_phrases(query)
        if not terms:
            return []

        docs = [self._get_indexed_doc(pub) for pub in publications]
        corpus = [d.weighted_tokens for d in docs]
        bm25 = BM25Okapi(corpus)
        raw_scores = bm25.get_scores(terms)

        # Normalize positive BM25 scores and check field/phrase overlap
        scored_rows: list[tuple[float, _IndexedDoc, list[str], list[str], list[str]]] = []
        term_set = set(terms)
        for idx, doc in enumerate(docs):
            base_score = float(raw_scores[idx])
            if math.isnan(base_score) or base_score < 0.0:
                base_score = 0.0

            matched_fields: list[str] = []
            matched_terms_set: set[str] = set()
            for fname, ftokens in doc.field_tokens.items():
                overlap = term_set & ftokens
                if overlap:
                    matched_fields.append(fname)
                    matched_terms_set.update(overlap)

            matched_phrases: list[str] = []
            for ph in phrases:
                clean_ph = normalized_phrase_haystack(ph)
                if clean_ph and clean_ph in doc.phrase_haystack:
                    matched_phrases.append(ph)

            # Enforce strict phrase satisfaction when caller passed quoted phrases,
            # while boosting documents containing the full phrase in title or body.
            if phrases and not matched_phrases:
                continue

            if not matched_terms_set and not matched_phrases:
                continue

            phrase_bonus = 0.0
            for ph in matched_phrases:
                clean_ph = normalized_phrase_haystack(ph)
                phrase_bonus += 6.0 if clean_ph in doc.title_haystack else 3.0

            # Add deterministic epsilon for field matches even when corpus DF == N on small sets
            field_bonus = 0.25 if "title" in matched_fields else 0.0
            final_score = base_score + phrase_bonus + field_bonus
            if final_score <= 0.0:
                final_score = 0.05 * len(matched_terms_set) + phrase_bonus + field_bonus

            scored_rows.append(
                (
                    final_score,
                    doc,
                    sorted(matched_terms_set),
                    matched_fields,
                    matched_phrases,
                )
            )

        scored_rows.sort(
            key=lambda row: (
                -row[0],
                -(row[1].publication.citation_count or 0),
                -(row[1].publication.publication_year or 0),
                row[1].publication.canonical_id,
            )
        )

        limit = top_k if top_k is not None else len(scored_rows)
        results: list[RankedPublication] = []
        for rank_idx, (score, doc, matched_terms, matched_fields, matched_phrases) in enumerate(
            scored_rows[:limit], start=1
        ):
            pub = doc.publication
            rounded = round(score, 4)
            parts: list[str] = []
            if matched_phrases:
                parts.append(f"exact phrase match ({', '.join(matched_phrases)})")
            if matched_terms:
                parts.append(
                    f"matched terms {', '.join(matched_terms[:6])} in {', '.join(matched_fields)}"
                )
            explanation = (
                f"BM25 lexical rank #{rank_idx} (score {rounded:.3f}): "
                + ("; ".join(parts) if parts else "lexical overlap")
            )
            results.append(
                RankedPublication(
                    publication=to_summary(pub),
                    rank=rank_idx,
                    score=rounded,
                    method="bm25",
                    breakdown=RetrievalScoreBreakdown(
                        bm25_score=rounded,
                        bm25_rank=rank_idx,
                        matched_terms=matched_terms,
                        matched_fields=matched_fields,
                        explanation=explanation,
                        abstract_present=bool(pub.abstract and pub.abstract.strip()),
                    ),
                )
            )
        return results
