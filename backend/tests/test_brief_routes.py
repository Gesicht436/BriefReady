from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import get_db
from app.db.models import Base
from app.main import app
from app.services import brief_service
from briefready_ai.schema import Candidate, CardSuggestion


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(
        brief_service,
        "extract",
        lambda _text: [Candidate(id="p1", category="feature", text="payments", quote="payments")],
    )
    monkeypatch.setattr(
        brief_service,
        "suggest_cards",
        lambda _points: [
            CardSuggestion(
                point_id="p1",
                question="What payment provider should be used?",
                options=["Stripe", "PayPal"],
            )
        ],
    )
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


def test_owner_can_create_edit_share_and_receive_client_answers(client: TestClient):
    created = client.post("/api/briefs", json={"text": "Add payments."})
    assert created.status_code == 200
    data = created.json()
    brief_id = data["brief"]["id"]
    assert data["brief"]["request_text"] == "Add payments."
    assert any(point["status"] == "missing" for point in data["brief"]["points"])
    owner_headers = {"X-Owner-Token": data["owner_token"]}
    card = data["brief"]["cards"][0]

    unauthorized = client.get(f"/api/briefs/{brief_id}")
    assert unauthorized.status_code == 422

    updated = client.patch(
        f"/api/briefs/{brief_id}",
        headers=owner_headers,
        json={"approved_card_ids": [card["id"]]},
    )
    assert updated.status_code == 200
    assert updated.json()["cards"][0]["approved"] is True

    share = client.post(f"/api/briefs/{brief_id}/share", headers=owner_headers)
    assert share.status_code == 200
    client_headers = {"X-Client-Token": share.json()["client_token"]}
    visible_cards = client.get("/api/answer", headers=client_headers)
    assert [item["id"] for item in visible_cards.json()["cards"]] == [card["id"]]

    answer = client.post(
        "/api/answer",
        headers=client_headers,
        json={"choices": {card["id"]: "Stripe"}},
    )
    assert answer.status_code == 204

    owner_view = client.get(f"/api/briefs/{brief_id}", headers=owner_headers)
    assert owner_view.json()["answers"] == {card["id"]: "Stripe"}


def test_editing_a_point_rechecks_its_evidence(client: TestClient):
    created = client.post("/api/briefs", json={"text": "Add payments."}).json()
    response = client.patch(
        f"/api/briefs/{created['brief']['id']}",
        headers={"X-Owner-Token": created["owner_token"]},
        json={
            "points": [
                {
                    "id": "p1",
                    "category": "feature",
                    "text": "payments with recurring billing",
                    "quote": "payments",
                }
            ]
        },
    )

    assert response.status_code == 200
    assert response.json()["points"][0]["status"] == "unclear"


def test_create_rejects_blank_and_oversized_requests(client: TestClient):
    blank = client.post("/api/briefs", json={"text": "   "})
    oversized = client.post("/api/briefs", json={"text": "x" * 12_001})

    assert blank.status_code == 422
    assert oversized.status_code == 422