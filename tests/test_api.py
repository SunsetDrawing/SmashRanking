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


def test_power_ranking_rejects_duplicate_tags():
    response = client.post(
        "/api/power-rankings/calculate",
        json={"players": ["SUNSET", "sunset"], "year": 2026, "rank_profile": "legacy"},
    )
    assert response.status_code == 422


def test_power_ranking_reports_missing_archives(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import api.archive_store

    monkeypatch.setattr(
        api.archive_store,
        "sync_player_archives",
        lambda tag, year: [
            f"data/players/{tag}/raw/event_entrants_{year}.json",
            f"data/players/{tag}/raw/supermajor_{year}.json",
        ],
    )
    response = client.post(
        "/api/power-rankings/calculate",
        json={"players": ["SUNSET", "Glutonny"], "year": 2026, "rank_profile": "legacy"},
    )
    assert response.status_code == 409
    payload = response.json()["detail"]
    assert payload["code"] == "PLAYER_ARCHIVES_UNAVAILABLE"
    assert {player["tag"] for player in payload["players"]} == {"SUNSET", "Glutonny"}


def test_power_ranking_rejects_unknown_scoring_profile():
    response = client.post(
        "/api/power-rankings/calculate",
        json={"players": ["SUNSET", "Glutonny"], "year": 2026, "rank_profile": "made_up"},
    )
    assert response.status_code == 422


def test_player_archive_status_reports_ready_archives(monkeypatch):
    import api.archive_store

    monkeypatch.setattr(api.archive_store, "sync_player_archives", lambda tag, year: [])
    response = client.get("/api/players/SUNSET/archive-status", params={"year": 2026})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ready"] is True
    assert payload["status"] == "ready"
    assert payload["missing_files"] == []


def test_player_archive_status_reports_missing_archives(monkeypatch):
    import api.archive_store

    monkeypatch.setattr(
        api.archive_store,
        "sync_player_archives",
        lambda tag, year: [f"data/players/{tag}/raw/supermajor_{year}.json"],
    )
    response = client.get("/api/players/SUNSET/archive-status", params={"year": 2026})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ready"] is False
    assert payload["status"] == "partial"
    assert payload["missing_files"] == ["data/players/SUNSET/raw/supermajor_2026.json"]
