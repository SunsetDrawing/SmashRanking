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


def test_player_collection_requires_server_github_token(monkeypatch):
    monkeypatch.delenv("SMASHRANKING_GITHUB_TOKEN", raising=False)
    response = client.post(
        "/api/players/SUNSET/collect",
        json={"startgg_user_id": 123, "startgg_player_id": 456, "year": 2026},
    )
    assert response.status_code == 503
    assert "pas configuré" in response.json()["detail"]


def test_player_collection_rejects_identity_not_in_public_index(monkeypatch):
    import api.app

    monkeypatch.setenv("SMASHRANKING_GITHUB_TOKEN", "test-token")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"players": [{
                "tag": "SUNSET",
                "startgg_user_id": "1409462",
                "startgg_player_id": "2168458",
            }]}

    monkeypatch.setattr(api.app.requests, "get", lambda *args, **kwargs: FakeResponse())
    response = client.post(
        "/api/players/SUNSET/collect",
        json={"startgg_user_id": 999, "startgg_player_id": 456, "year": 2026},
    )
    assert response.status_code == 422


def test_player_collection_dispatches_verified_public_identity(monkeypatch):
    import api.app

    monkeypatch.setenv("SMASHRANKING_GITHUB_TOKEN", "test-token")

    class FakeIndexResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"players": [{
                "tag": "SUNSET",
                "startgg_user_id": "1409462",
                "startgg_player_id": "2168458",
            }]}

    class FakeDispatchResponse:
        status_code = 204

    calls = []
    monkeypatch.setattr(api.app.requests, "get", lambda *args, **kwargs: FakeIndexResponse())
    monkeypatch.setattr(
        api.app.requests,
        "post",
        lambda *args, **kwargs: calls.append(kwargs) or FakeDispatchResponse(),
    )
    response = client.post(
        "/api/players/SUNSET/collect",
        json={"startgg_user_id": 1409462, "startgg_player_id": 2168458, "year": 2026},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert calls[0]["json"]["inputs"]["player_tag"] == "SUNSET"
    assert calls[0]["json"]["inputs"]["startgg_player_id"] == "2168458"



def test_player_archive_status_exposes_partial_manifest(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import config.paths
    import config.settings
    import api.archive_store

    raw = tmp_path / "data" / "players" / "SUNSET" / "raw"
    raw.mkdir(parents=True)
    manifest_path = raw / "archive_manifest_2026.json"
    manifest_path.write_text(
        '{"status":"partial","expected_event_count":498,"retrieved_event_count":249,"missing_event_count":249}',
        encoding="utf-8",
    )
    paths = SimpleNamespace(
        event_entrants=raw / "event_entrants_2026.json",
        supermajor=raw / "supermajor_2026.json",
        archive_manifest=manifest_path,
    )
    monkeypatch.setattr(config.paths, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(config.settings, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(api.archive_store, "sync_player_archives", lambda tag, year: [])

    response = client.get("/api/players/SUNSET/archive-status", params={"year": 2026})

    assert response.status_code == 200
    payload = response.json()
    assert payload["ready"] is False
    assert payload["status"] == "partial"
    assert payload["partial"] is True
    assert payload["archive"]["expected_event_count"] == 498


def test_power_ranking_requires_consent_for_partial_archives(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import config.paths
    import api.archive_store

    raw = tmp_path / "raw"
    raw.mkdir()
    manifest = raw / "archive_manifest_2026.json"
    manifest.write_text(
        '{"status":"partial","expected_event_count":498,"retrieved_event_count":249,"missing_event_count":249}',
        encoding="utf-8",
    )
    paths = SimpleNamespace(
        event_entrants=raw / "event_entrants_2026.json",
        supermajor=raw / "supermajor_2026.json",
        archive_manifest=manifest,
    )
    monkeypatch.setattr(config.paths, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(api.archive_store, "sync_player_archives", lambda tag, year: [])

    response = client.post(
        "/api/power-rankings/calculate",
        json={"players": ["SUNSET", "Glutonny"], "year": 2026, "rank_profile": "legacy"},
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "PARTIAL_ARCHIVES_REQUIRES_CONSENT"
    assert detail["players"][0]["missing_event_count"] == 249


def test_power_ranking_can_use_partial_archives_after_consent(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import config.paths
    import api.archive_store
    import ranking.build_power_ranking as builder

    raw = tmp_path / "raw"
    raw.mkdir()
    manifest = raw / "archive_manifest_2026.json"
    manifest.write_text(
        '{"status":"partial","expected_event_count":498,"retrieved_event_count":249,"missing_event_count":249}',
        encoding="utf-8",
    )
    paths = SimpleNamespace(
        event_entrants=raw / "event_entrants_2026.json",
        supermajor=raw / "supermajor_2026.json",
        archive_manifest=manifest,
    )
    monkeypatch.setattr(config.paths, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(api.archive_store, "sync_player_archives", lambda tag, year: [])
    monkeypatch.setattr(
        builder,
        "build_power_ranking",
        lambda *args, **kwargs: {"partial": True, "players_count": 2},
    )

    response = client.post(
        "/api/power-rankings/calculate",
        json={
            "players": ["SUNSET", "Glutonny"],
            "year": 2026,
            "rank_profile": "legacy",
            "allow_partial_archives": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["partial"] is True
