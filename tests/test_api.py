from fastapi.testclient import TestClient

from api.app import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "smashranking-api",
    }


def test_player_search_returns_configured_sunset():
    response = client.get("/api/players", params={"q": "sun"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["players"][0]["tag"] == "SUNSET"
    assert payload["players"][0]["startgg_player_id"] == 2168458


def test_player_search_is_case_insensitive():
    response = client.get("/api/players", params={"q": "SUNSET"})

    assert response.status_code == 200
    assert response.json()["count"] == 1


def test_unknown_player_returns_404():
    response = client.get("/api/players/UNKNOWN")

    assert response.status_code == 404


def test_invalid_profile_url_is_rejected():
    response = client.post(
        "/api/identity/resolve",
        json={"profile_url": "https://example.com/not-a-startgg-profile"},
    )

    assert response.status_code == 422
