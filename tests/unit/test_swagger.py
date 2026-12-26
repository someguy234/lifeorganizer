"""Tests for Swagger UI and OpenAPI JSON/YAML endpoints."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings


def _build_app(tmp_path: Path, *, api_token: str | None = None):
    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "swagger_test.db",
        LIFEORG_CACHE_DIR=tmp_path / "cache",
        LIFEORG_VAULTS_DIR=tmp_path / "vaults",
        LIFEORG_API_TOKEN=api_token,
        LIFEORG_BACKUP_ENABLED=False,
    )
    return create_app(settings=settings, start_worker=False)


def test_swagger_and_openapi_endpoints_served_before_spa(tmp_path: Path):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        for ui_path in ("/swagger", "/docs", "/api/v1/swagger", "/api/v1/docs"):
            res = client.get(ui_path)
            assert res.status_code == 200, ui_path
            assert "text/html" in res.headers["content-type"]
            assert "swagger-ui" in res.text.lower()
            assert "persistAuthorization" in res.text

        redoc = client.get("/redoc")
        assert redoc.status_code == 200
        assert "redoc" in redoc.text.lower()

        spec_json = client.get("/openapi.json")
        assert spec_json.status_code == 200
        schema = spec_json.json()

        spec_json_v1 = client.get("/api/v1/openapi.json")
        assert spec_json_v1.status_code == 200
        assert spec_json_v1.json() == schema

        for yaml_path in ("/openapi.yaml", "/api/v1/openapi.yaml"):
            spec_yaml = client.get(yaml_path)
            assert spec_yaml.status_code == 200, yaml_path
            assert "application/yaml" in spec_yaml.headers["content-type"]
            parsed = yaml.safe_load(spec_yaml.text)
            assert parsed == schema


def test_openapi_schema_has_typed_responses_tags_and_bearer_auth(tmp_path: Path):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    assert schema["info"]["title"] == "LifeOrganizer API"
    tag_names = {t["name"] for t in schema["tags"]}
    assert {
        "health",
        "auth",
        "ingest",
        "items",
        "taxonomy",
        "workflows",
        "search",
        "vaults",
        "feeds",
        "notion",
    }.issubset(tag_names)

    security_schemes = schema["components"]["securitySchemes"]
    assert "BearerAuth" in security_schemes
    assert security_schemes["BearerAuth"]["type"] == "http"
    assert security_schemes["BearerAuth"]["scheme"] == "bearer"

    paths = schema["paths"]
    for expected_path in (
        "/api/v1/health",
        "/api/v1/ingest",
        "/api/v1/ingest/content",
        "/api/v1/items",
        "/api/v1/collections",
        "/api/v1/workflows",
        "/api/v1/search/ask",
        "/api/v1/vaults",
        "/api/v1/feeds",
        "/api/v1/notion/bindings",
    ):
        assert expected_path in paths

    # Ensure Swagger/OpenAPI helper routes are excluded from the spec itself
    for hidden_path in ("/swagger", "/openapi.yaml", "/api/v1/openapi.json", "/api/v1/openapi.yaml"):
        assert hidden_path not in paths

    # Verify JSON endpoints expose typed component schemas instead of untyped dicts
    items_get_schema = paths["/api/v1/items"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert items_get_schema == {"$ref": "#/components/schemas/KnowledgeItemListResponse"}

    ingest_post_schema = paths["/api/v1/ingest"]["post"]["responses"]["202"]["content"][
        "application/json"
    ]["schema"]
    assert ingest_post_schema == {"$ref": "#/components/schemas/IngestResponse"}

    ingest_content_schema = paths["/api/v1/ingest/content"]["post"]["responses"]["202"]["content"][
        "application/json"
    ]["schema"]
    assert ingest_content_schema == {"$ref": "#/components/schemas/IngestResponse"}

    ask_post_schema = paths["/api/v1/search/ask"]["post"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert ask_post_schema == {"$ref": "#/components/schemas/AskSearchResponse"}


def test_swagger_accessible_when_auth_enabled_while_api_remains_protected(tmp_path: Path):
    app = _build_app(tmp_path, api_token="super-secret-token")
    with TestClient(app) as client:
        assert client.get("/swagger").status_code == 200
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/openapi.yaml").status_code == 200

        # Protected API routes still require authentication
        assert client.get("/api/v1/items").status_code == 401
        ok = client.get(
            "/api/v1/items",
            headers={"Authorization": "Bearer super-secret-token"},
        )
        assert ok.status_code == 200
        assert ok.json() == {"items": [], "total": 0}


def test_typed_response_models_validate_runtime_payloads(tmp_path: Path):
    app = _build_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/collections").status_code == 200
        assert client.get("/api/v1/tags").status_code == 200
        assert client.get("/api/v1/workflows").status_code == 200
        assert client.get("/api/v1/items").status_code == 200
        assert client.get("/api/v1/jobs").status_code == 200
        assert client.get("/api/v1/sources").status_code == 200
        assert client.get("/api/v1/vaults").status_code == 200
        assert client.get("/api/v1/feeds").status_code == 200
        assert client.get("/api/v1/notion/bindings").status_code == 200
