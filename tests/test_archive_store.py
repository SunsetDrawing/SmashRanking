from pathlib import Path
from types import SimpleNamespace

import pytest

from api import archive_store


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload if payload is not None else []

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_sync_player_archives_downloads_and_validates_json(tmp_path, monkeypatch):
    entrants = tmp_path / "raw" / "event_entrants_2026.json"
    supermajor = tmp_path / "raw" / "supermajor_2026.json"
    paths = SimpleNamespace(event_entrants=entrants, supermajor=supermajor, archive_manifest=tmp_path / "raw" / "archive_manifest_2026.json")
    monkeypatch.setattr(archive_store, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(archive_store, "PROJECT_DIR", tmp_path)
    requested_urls = []
    def fake_get(url, timeout):
        requested_urls.append(url)
        if "archive_manifest_" in url:
            return FakeResponse(payload={"status": "partial", "expected_event_count": 4, "retrieved_event_count": 3})
        return FakeResponse(payload=[{"eventId": "123"}])

    monkeypatch.setattr(archive_store, "requests", SimpleNamespace(get=fake_get))

    missing = archive_store.sync_player_archives("Test Player", 2026)

    assert missing == []
    assert len(requested_urls) == 3
    assert all("Test%2520Player" in url for url in requested_urls)
    assert entrants.exists() and supermajor.exists()
    assert '"eventId": "123"' in entrants.read_text(encoding="utf-8")
    assert '"status": "partial"' in paths.archive_manifest.read_text(encoding="utf-8")


def test_sync_player_archives_reports_missing_remote_files(tmp_path, monkeypatch):
    entrants = tmp_path / "raw" / "event_entrants_2026.json"
    supermajor = tmp_path / "raw" / "supermajor_2026.json"
    paths = SimpleNamespace(event_entrants=entrants, supermajor=supermajor, archive_manifest=tmp_path / "raw" / "archive_manifest_2026.json")
    monkeypatch.setattr(archive_store, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(archive_store, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(archive_store, "requests", SimpleNamespace(
        get=lambda url, timeout: FakeResponse(status_code=404)
    ))

    missing = archive_store.sync_player_archives("SUNSET", 2026)

    assert len(missing) == 2
    assert not entrants.exists()
    assert not supermajor.exists()


def test_sync_player_archives_rejects_non_list_payload(tmp_path, monkeypatch):
    paths = SimpleNamespace(
        event_entrants=tmp_path / "raw" / "event_entrants_2026.json",
        supermajor=tmp_path / "raw" / "supermajor_2026.json",
        archive_manifest=tmp_path / "raw" / "archive_manifest_2026.json",
    )
    monkeypatch.setattr(archive_store, "get_player_paths", lambda tag, year: paths)
    monkeypatch.setattr(archive_store, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(archive_store, "requests", SimpleNamespace(
        get=lambda url, timeout: FakeResponse(payload={"unexpected": True})
    ))

    with pytest.raises(RuntimeError, match="liste requise"):
        archive_store.sync_player_archives("SUNSET", 2026)
