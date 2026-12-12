# INFRASCAPE Python Backend

FastAPI + Python 3.13 service layer for INFRASCAPE scientific literature discovery, search/IR, grounded RAG, evaluation, and MCP server integration.

## Local Setup

```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\pip.exe install -e "backend[dev]"
```

## Run the API Server

```powershell
.\backend\.venv\Scripts\uvicorn.exe infrascape.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Health, readiness & discovery endpoints:
- `GET http://127.0.0.1:8000/api/health`
- `GET http://127.0.0.1:8000/api/ready`
- `GET http://127.0.0.1:8000/api/providers/status`
- `GET http://127.0.0.1:8000/api/search?q=Higgs`
- `GET http://127.0.0.1:8000/api/publications/lookup?id=inspire:1124337`
- `GET http://127.0.0.1:8000/api/authors/{author_id}`
- `GET http://127.0.0.1:8000/api/institutions/{institution_id}`
- `GET http://127.0.0.1:8000/api/collaborations/{name}`

## Run Tests & Linting

```powershell
.\backend\.venv\Scripts\pytest.exe backend\tests -m "not live"
.\backend\.venv\Scripts\pytest.exe backend\tests -m live
.\backend\.venv\Scripts\ruff.exe check backend
```
