from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_documents_endpoint() -> None:
    response = client.get("/api/documents")
    assert response.status_code == 200
    documents = response.json()
    assert len(documents) == 14
    assert any(doc["doc_id"] == "gost1583" for doc in documents)


def test_pdf_is_served_inline() -> None:
    """Кириллическое имя файла не должно ломать Content-Disposition."""
    response = client.get("/api/documents/gost1583/file")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content[:4] == b"%PDF"
    assert "inline" in response.headers["content-disposition"]


def test_dialog_lifecycle_and_journal() -> None:
    created = client.post("/api/dialogs", json={"user": "Инженер ОТК"})
    assert created.status_code == 200
    dialog = created.json()
    assert dialog["user"] == "Инженер ОТК"

    listed = client.get("/api/dialogs?user=Инженер ОТК").json()
    assert any(item["id"] == dialog["id"] for item in listed)

    detail = client.get(f"/api/dialogs/{dialog['id']}")
    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    deleted = client.delete(f"/api/dialogs/{dialog['id']}")
    assert deleted.status_code == 200


def test_feedback_requires_existing_answer() -> None:
    response = client.post(
        "/api/messages/msg_missing/feedback",
        json={"verdict": "suitable", "comment": "тест", "user": "Технолог"},
    )
    assert response.status_code == 404


def test_health_shape() -> None:
    response = client.get("/api/health")
    assert response.status_code in (200, 503)
    body = response.json()
    assert "search" in body and "llm" in body
