"""Tests for Milestone 1 backend health, readiness, config safety, and DB migrations."""

from fastapi.testclient import TestClient

from infrascape.config import Settings
from infrascape.main import create_app


def test_health_and_readiness_with_in_memory_db() -> None:
    settings = Settings(
        infrascape_env="test",
        infrascape_database_url="sqlite:///:memory:",
        llm_provider="openai",
        llm_api_key="sk-secret-must-never-leak",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        health_res = client.get("/api/health")
        assert health_res.status_code == 200
        body = health_res.json()
        assert body["status"] == "ok"
        assert body["database"]["ok"] is True
        assert body["database"]["detail"] == "schema_v3"
        assert body["config"]["llm_configured"] is True
        assert "sk-secret-must-never-leak" not in health_res.text

        ready_res = client.get("/api/ready")
        assert ready_res.status_code == 200
        assert ready_res.json()["ready"] is True
