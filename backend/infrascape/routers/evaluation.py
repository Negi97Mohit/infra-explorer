"""FastAPI routes exposing reproducible retrieval evaluation reports and datasets."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter

from infrascape.eval.runner import (
    DEFAULT_DATASETS_DIR,
    DEFAULT_RESULTS_DIR,
    LATEST_RESULT_FILENAME,
)

router = APIRouter(prefix="/api/evaluation", tags=["retrieval-evaluation"])


@router.get("/retrieval")
async def get_retrieval_evaluation_report() -> dict[str, Any]:
    """Return latest recorded retrieval evaluation metrics, or explicit NOT_EXECUTED state."""
    latest_path = DEFAULT_RESULTS_DIR / LATEST_RESULT_FILENAME
    manifest_path = DEFAULT_DATASETS_DIR / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else None
    )

    if not latest_path.exists():
        return {
            "status": "NOT_EXECUTED",
            "executed_at": None,
            "dataset": manifest,
            "configuration": None,
            "summary": None,
            "per_query": None,
            "message": (
                "Retrieval benchmark has not been executed yet. "
                "Run 'python -m infrascape.eval.runner' to compute metrics."
            ),
        }

    return json.loads(latest_path.read_text(encoding="utf-8"))
