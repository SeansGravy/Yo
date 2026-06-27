from __future__ import annotations

from fastapi.testclient import TestClient

from yo_agent.api import MAX_UPLOAD_BYTES, create_api


def test_health_index_and_libraries(application) -> None:
    client = TestClient(create_api(application))
    assert client.get("/api/health").json()["status"] == "ok"
    assert "Yo Local Agent" in client.get("/").text
    assert client.get("/api/libraries").json() == {"libraries": []}


def test_ingest_research_and_run(application) -> None:
    client = TestClient(create_api(application))
    response = client.post(
        "/api/ingest",
        data={"library": "docs"},
        files={"files": ("alpha.md", b"alpha payment facts " * 100, "text/markdown")},
    )
    assert response.status_code == 200
    assert response.json()["count"] == 1
    result = client.post("/api/research", json={"question": "alpha payment", "library": "docs"})
    assert result.status_code == 200
    run_id = result.json()["run_id"]
    assert client.get(f"/api/runs/{run_id}").status_code == 200
    assert client.get("/api/runs/missing").status_code == 404


def test_api_validation_and_upload_limit(application) -> None:
    client = TestClient(create_api(application))
    assert client.post("/api/ask", json={"question": "x", "library": "missing"}).status_code == 422
    oversized = b"x" * (MAX_UPLOAD_BYTES + 1)
    response = client.post(
        "/api/ingest",
        data={"library": "docs"},
        files={"files": ("large.txt", oversized, "text/plain")},
    )
    assert response.status_code == 413
