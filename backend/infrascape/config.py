"""Environment-based configuration for INFRASCAPE backend."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    infrascape_env: Literal["development", "test", "production"] = "development"
    infrascape_host: str = "127.0.0.1"
    infrascape_port: int = 8000
    infrascape_log_level: str = "INFO"
    infrascape_cors_origins: str = (
        "http://localhost:8080,http://127.0.0.1:8080,"
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )
    infrascape_cors_allow_credentials: bool = False

    infrascape_database_url: str = "sqlite:///./data/infrascape.db"
    infrascape_cache_ttl_seconds: int = 3600

    inspire_api_base_url: str = "https://inspirehep.net/api"
    arxiv_api_base_url: str = "https://export.arxiv.org/api/query"
    openalex_api_base_url: str = "https://api.openalex.org"
    openalex_email: str | None = None
    openalex_api_key: SecretStr | None = None
    crossref_api_base_url: str = "https://api.crossref.org"
    crossref_mailto: str | None = None
    http_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)
    http_max_retries: int = Field(default=3, ge=0, le=10)

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = Field(default=16, ge=1, le=256)
    inline_embed_limit: int = Field(default=32, ge=1, le=500)
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_top_n: int = Field(default=25, ge=1, le=200)
    rrf_k: int = Field(default=60, ge=1, le=1000)
    retrieval_timeout_seconds: float = Field(default=180.0, ge=1.0, le=600.0)
    retrieval_allow_model_download: bool = True
    vector_backend: Literal["auto", "sqlite-vec", "numpy"] = "auto"
    vector_index_dir: str = "./data/vectors"

    llm_provider: Literal["none", "openai", "anthropic", "gemini", "ollama"] = "none"
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None

    @property
    def cors_origins_list(self) -> list[str]:
        origins: list[str] = []
        for raw in self.infrascape_cors_origins.split(","):
            origin = raw.strip().rstrip("/")
            if origin and origin != "*" and origin not in origins:
                origins.append(origin)
        return origins

    @property
    def sqlite_path(self) -> Path | None:
        prefix = "sqlite:///"
        if not self.infrascape_database_url.startswith(prefix):
            return None
        raw = self.infrascape_database_url[len(prefix) :]
        if raw == ":memory:":
            return None
        return Path(raw)

    def safe_summary(self) -> dict[str, object]:
        """Return non-secret configuration diagnostics for health/settings views."""
        return {
            "env": self.infrascape_env,
            "database_backend": "sqlite" if self.infrascape_database_url.startswith("sqlite") else "postgres",
            "llm_provider": self.llm_provider,
            "llm_configured": self.llm_provider != "none"
            and (self.llm_provider == "ollama" or self.llm_api_key is not None),
            "openalex_polite_pool": bool(self.openalex_email or self.openalex_api_key),
            "crossref_polite_pool": bool(self.crossref_mailto),
            "embedding_model": self.embedding_model,
            "embedding_batch_size": self.embedding_batch_size,
            "reranker_model": self.reranker_model,
            "reranker_top_n": self.reranker_top_n,
            "rrf_k": self.rrf_k,
            "vector_backend": self.vector_backend,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
