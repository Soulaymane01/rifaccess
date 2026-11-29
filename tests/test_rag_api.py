import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402

from api.rag import db  # noqa: E402
from api.rag_main import app  # noqa: E402

client = TestClient(app)


def _health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    return response.json()


def test_health_and_index():
    health = _health()
    if health["database"].get("status") != "ok" or not health["index"].get("loaded"):
        pytest.skip("PostGIS/RAG index not available")
    assert health["database"]["tables"]["r1_villages"] == 792
    assert health["index"]["entities"]["douar"] == 3017


def test_chat_count_question():
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    response = client.post(
        "/api/v1/chat",
        json={"message": "Combien de douars compte le pilote de Chefchaouen ?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "792" in data["answer"]
    assert "580" in data["answer"]
    assert data["session_id"]


def test_unlocated_douar_never_becomes_zero():
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    row = db.fetch_one(
        "select douar_code from r1_villages where geolocation_confidence = 'unlocated' limit 1"
    )
    if not row:
        pytest.skip("No unlocated douar in this dataset")
    response = client.post(
        "/api/v1/chat",
        json={"message": f"Donne-moi le profil du douar {row['douar_code']}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "non localisé" in data["answer"].lower() or "non localisee" in data["answer"].lower()
    assert data["map_focus"] is None
    assert data["facts"].get("unlocated") is True
