"""Dense embedding generation with lazy CPU loading, batching, and event-loop isolation."""

from __future__ import annotations

import asyncio
import hashlib
import threading
from collections.abc import Callable
from typing import Any

import numpy as np
import structlog

from infrascape.models import Publication

logger = structlog.get_logger(__name__)


class ModelUnavailableError(RuntimeError):
    """Raised cleanly when an embedding or cross-encoder model cannot be loaded or run."""


def build_embedding_text(pub: Publication) -> tuple[str, bool]:
    """Build passage text from title and abstract (handling missing abstracts gracefully)."""
    title = pub.title.strip()
    abstract = (pub.abstract or "").strip()
    if abstract:
        return f"Title: {title}\n\nAbstract: {abstract}", True

    meta_parts: list[str] = []
    if pub.collaborations:
        meta_parts.append("Collaborations: " + ", ".join(pub.collaborations[:4]))
    if pub.topics:
        meta_parts.append("Topics: " + ", ".join(pub.topics[:6]))
    if pub.journal:
        meta_parts.append(f"Journal: {pub.journal}")
    suffix = ("\n" + " | ".join(meta_parts)) if meta_parts else ""
    return f"Title: {title}{suffix}", False


def compute_embedding_content_hash(
    pub: Publication,
    *,
    model_name: str,
    model_version: str,
) -> str:
    """Hash publication text + active model metadata to skip re-embedding unchanged records."""
    text, abstract_present = build_embedding_text(pub)
    payload = f"{model_name}::{model_version}::{int(abstract_present)}::{text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _l2_normalize(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (arr / norms).astype(np.float32, copy=False)


class EmbeddingProvider:
    """Lazy-loaded CPU SentenceTransformer encoder with injectable test backend."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        *,
        batch_size: int = 16,
        allow_download: bool = True,
        model_version: str = "1.5",
        encoder_fn: Callable[[list[str]], np.ndarray] | None = None,
    ) -> None:
        self.model_name = model_name
        self.batch_size = max(1, batch_size)
        self.allow_download = allow_download
        self.model_version = model_version
        self._encoder_fn = encoder_fn
        self._model: Any = None
        self._dimensions: int | None = None
        self._lock = threading.Lock()
        self._load_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._encoder_fn is not None or self._model is not None

    @property
    def dimensions(self) -> int | None:
        return self._dimensions

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def _ensure_model(self) -> Any:
        if self._encoder_fn is not None:
            return None
        if self._model is not None:
            return self._model

        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer

                try:
                    model = SentenceTransformer(
                        self.model_name,
                        device="cpu",
                        local_files_only=True,
                    )
                except OSError:
                    if not self.allow_download:
                        raise
                    model = SentenceTransformer(
                        self.model_name,
                        device="cpu",
                        local_files_only=False,
                    )
                dim_fn = getattr(model, "get_embedding_dimension", None) or getattr(
                    model, "get_sentence_embedding_dimension", None
                )
                dim = dim_fn() if callable(dim_fn) else None
                if dim is not None:
                    self._dimensions = int(dim)
                self._model = model
                self._load_error = None
                logger.info(
                    "retrieval.embedding_model_loaded",
                    model_name=self.model_name,
                    dimensions=self._dimensions,
                    allow_download=self.allow_download,
                )
                return self._model
            except Exception as exc:
                self._load_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "retrieval.embedding_model_unavailable",
                    model_name=self.model_name,
                    error=self._load_error,
                )
                raise ModelUnavailableError(
                    f"Embedding model '{self.model_name}' unavailable: {exc}"
                ) from exc

    def _encode_sync(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dimensions or 0), dtype=np.float32)

        if self._encoder_fn is not None:
            raw = self._encoder_fn(texts)
            normed = _l2_normalize(raw)
            self._dimensions = int(normed.shape[1])
            return normed

        model = self._ensure_model()
        raw = model.encode(
            texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        normed = _l2_normalize(raw)
        self._dimensions = int(normed.shape[1])
        return normed

    async def encode_passages(self, texts: list[str]) -> np.ndarray:
        """Encode publication passages off the FastAPI event loop in batches."""
        return await asyncio.to_thread(self._encode_sync, texts)

    async def encode_query(self, query: str) -> np.ndarray:
        """Encode search query off the event loop, applying BGE retrieval prefix if applicable."""
        formatted = query.strip()
        if "bge-" in self.model_name.lower() and self._encoder_fn is None:
            formatted = f"Represent this sentence for searching relevant passages: {formatted}"
        vectors = await asyncio.to_thread(self._encode_sync, [formatted])
        return vectors[0]
