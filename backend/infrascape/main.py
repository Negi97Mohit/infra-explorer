"""FastAPI application entrypoint for INFRASCAPE."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime

import structlog
from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from infrascape import __version__
from infrascape.config import Settings, get_settings
from infrascape.db import Database
from infrascape.logging import configure_logging
from infrascape.routers.discovery import router as discovery_router
from infrascape.routers.evaluation import router as evaluation_router
from infrascape.routers.retrieval import router as retrieval_router
from infrascape.services.literature import LiteratureService
from infrascape.services.retrieval.service import RetrievalService

logger = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    literature_service: LiteratureService | None = None,
    retrieval_service: RetrievalService | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(
        level=cfg.infrascape_log_level,
        json_logs=cfg.infrascape_env == "production",
    )
    db = Database(cfg.infrascape_database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize()
        lit = literature_service or LiteratureService(db=db, settings=cfg)
        ret = retrieval_service or RetrievalService(db=db, settings=cfg, literature=lit)
        app.state.settings = cfg
        app.state.db = db
        app.state.literature = lit
        app.state.retrieval = ret
        logger.info("infrascape.startup", version=__version__, config=cfg.safe_summary())
        try:
            yield
        finally:
            if literature_service is None:
                await lit.aclose()
            db.close()
            logger.info("infrascape.shutdown")

    app = FastAPI(
        title="INFRASCAPE API",
        version=__version__,
        description="Scientific Literature Intelligence, Discovery, and WLCG Federation API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=cfg.infrascape_cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type"],
    )

    app.include_router(discovery_router)
    app.include_router(retrieval_router)
    app.include_router(evaluation_router)

    @app.get("/api/health", tags=["system"])
    async def health() -> dict[str, object]:
        db_ok, db_detail = db.health_check()
        return {
            "status": "ok" if db_ok else "degraded",
            "service": "infrascape-backend",
            "version": __version__,
            "timestamp": datetime.now(UTC).isoformat(),
            "database": {"ok": db_ok, "detail": db_detail},
            "config": cfg.safe_summary(),
        }

    @app.get("/api/ready", tags=["system"])
    async def ready() -> JSONResponse:
        db_ok, db_detail = db.health_check()
        payload = {
            "ready": db_ok,
            "database": {"ok": db_ok, "detail": db_detail},
        }
        code = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(content=payload, status_code=code)

    return app


app = create_app()
