"""Scientific text normalization, tokenization, and phrase extraction for BM25 retrieval."""

from __future__ import annotations

import re
import unicodedata

# Generic English function words removed from lexical matching.
# Short scientific tokens (qcd, lhc, eft, gnn, ml, sm, bsm, cms, cp, 2d, 4l) are preserved.
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "here",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "more",
        "most",
        "no",
        "not",
        "of",
        "on",
        "or",
        "other",
        "our",
        "over",
        "recent",
        "same",
        "several",
        "should",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "under",
        "using",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "will",
        "with",
        "within",
        "without",
    }
)

_LATEX_COMMAND_MAP = {
    r"\\rightarrow": " ",
    r"\\to": " ",
    r"\\times": " ",
    r"\\cdot": " ",
    r"\\sqrt": " sqrt ",
    r"\\ell": "l",
    r"\\mu": "mu",
    r"\\tau": "tau",
    r"\\nu": "nu",
    r"\\gamma": "gamma",
    r"\\alpha": "alpha",
    r"\\beta": "beta",
    r"\\sigma": "sigma",
    r"\\lambda": "lambda",
    r"\\pi": "pi",
    r"\\phi": "phi",
    r"\\psi": "psi",
    r"\\chi": "chi",
    r"\\omega": "omega",
    r"\\bar": "bar",
}

_IDENTIFIER_RE = re.compile(
    r"(?:10\.\d{4,9}/[-._;()/:a-z0-9]+|"
    r"[a-z-]+(?:\.[a-z-]+)?/\d{7}(?:v\d+)?|"
    r"\d{4}\.\d{4,5}(?:v\d+)?)",
    re.IGNORECASE,
)
_COMPOUND_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_/\.][a-z0-9]+)*", re.IGNORECASE)
_PHRASE_RE = re.compile(r'"([^"]+)"')


def normalize_scientific_text(text: str) -> str:
    """Normalize unicode, Greek/LaTeX math fragments, and whitespace while keeping identifiers."""
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", text)
    for pattern, repl in _LATEX_COMMAND_MAP.items():
        norm = re.sub(pattern, repl, norm, flags=re.IGNORECASE)
    # Remove remaining TeX braces/dollar wrappers without eating identifiers
    norm = re.sub(r"\\([a-zA-Z]+)", r" \1 ", norm)
    norm = norm.replace("$", " ").replace("{", " ").replace("}", " ").replace("^", " ")
    norm = norm.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    return re.sub(r"\s+", " ", norm).strip().lower()


def _dedupe_preserve_order(tokens: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def tokenize_scientific(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Tokenize scientific text preserving identifiers, hyphenated terms, and component subtokens."""
    norm = normalize_scientific_text(text)
    if not norm:
        return []

    tokens: list[str] = []

    # 1. Extract explicit DOIs and arXiv identifiers intact and strip them before sub-splitting
    for match in _IDENTIFIER_RE.finditer(norm):
        ident = match.group(0).rstrip(".,;:)")
        if ident:
            tokens.append(ident)
            stripped_ver = re.sub(r"v\d+$", "", ident)
            if stripped_ver and stripped_ver != ident:
                tokens.append(stripped_ver)

    remainder_norm = _IDENTIFIER_RE.sub(" ", norm)

    # 2. Extract compound alphanumeric tokens and emit split sub-tokens where meaningful
    for raw_tok in _COMPOUND_TOKEN_RE.findall(remainder_norm):
        tok = raw_tok.strip(".-_/")
        if not tok:
            continue
        is_stop = remove_stopwords and tok in _STOPWORDS
        if not is_stop and (len(tok) >= 2 or tok.isdigit()):
            tokens.append(tok)

        if any(sep in tok for sep in ("-", "/", "_", ".")):
            parts = re.split(r"[-_/.]+", tok)
            for part in parts:
                if not part:
                    continue
                if remove_stopwords and part in _STOPWORDS:
                    continue
                if len(part) >= 2 or part.isdigit():
                    tokens.append(part)
            # Also add concatenated form for terms like "b-tagging" -> "btagging" or "anti-kt" -> "antikt"
            if "-" in tok:
                joined = tok.replace("-", "")
                if len(joined) >= 3 and joined not in _STOPWORDS:
                    tokens.append(joined)

    return tokens


def parse_query_terms_and_phrases(query: str) -> tuple[list[str], list[str], str]:
    """Parse quoted phrases and unquoted lexical query tokens."""
    phrases: list[str] = []
    for m in _PHRASE_RE.finditer(query):
        phrase_norm = normalize_scientific_text(m.group(1))
        if phrase_norm:
            phrases.append(phrase_norm)
    remainder = _PHRASE_RE.sub(" ", query)
    terms = _dedupe_preserve_order(tokenize_scientific(remainder, remove_stopwords=True))
    # Add phrase constituent tokens so BM25 retrieves candidate documents before phrase boost
    for ph in phrases:
        for tok in tokenize_scientific(ph, remove_stopwords=True):
            if tok not in terms:
                terms.append(tok)
    if not terms:
        terms = _dedupe_preserve_order(tokenize_scientific(query, remove_stopwords=False))
    return terms, phrases, normalize_scientific_text(remainder)


def normalized_phrase_haystack(text: str) -> str:
    """Reduce text to punctuation-normalized word stream for reliable phrase matching."""
    norm = normalize_scientific_text(text)
    if not norm:
        return ""
    cleaned = re.sub(r"[^a-z0-9./-]+", " ", norm)
    return re.sub(r"\s+", " ", cleaned).strip()
