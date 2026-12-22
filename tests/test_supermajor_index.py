import json
import sqlite3

import pytest

from collectors.supermajor_index import (
    SupermajorLinkError,
    collect_linked_player,
    find_player_events,
    load_verified_links,
)
from config.players import Player, resolve_supermajor_player_id


def test_load_verified_links_ignores_candidates_and_rejected(tmp_path):
    source = tmp_path / "links.json"
    source.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "10", "supermajor_player_id": "S10", "status": "verified"},
            {"startgg_player_id": "11", "supermajor_player_id": "S11", "status": "candidate"},
            {"startgg_player_id": "12", "supermajor_player_id": "S12", "status": "rejected"},
        ],
    }), encoding="utf-8")

    assert load_verified_links(source) == {"10": "S10"}


def test_load_verified_links_rejects_duplicate_supermajor_identity(tmp_path):
    source = tmp_path / "links.json"
    source.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "10", "supermajor_player_id": "SAME", "status": "verified"},
            {"startgg_player_id": "11", "supermajor_player_id": "SAME", "status": "verified"},
        ],
    }), encoding="utf-8")

    with pytest.raises(SupermajorLinkError, match="assigned more than once"):
        load_verified_links(source)


def test_find_player_events_only_returns_mapped_events():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO tournaments VALUES ('1', 'Tournament A', 100);
        INSERT INTO events VALUES ('101', '1', 'Singles');
        INSERT INTO events VALUES ('102', '1', 'Doubles');
        INSERT INTO player_appearances VALUES ('10', '101');
        INSERT INTO player_appearances VALUES ('10', '102');
    """)

    events = find_player_events(db, "10", {"101": "S101"})
    assert events == [{
        "eventId": "101",
        "event": "Singles",
        "tournament": "Tournament A",
        "supermajor_event_id": "S101",
    }]
    db.close()


def test_curated_event_year_is_preserved_and_can_cover_event_outside_index(tmp_path):
    from collectors.supermajor_index import load_curated_player_events

    registry = tmp_path / "player-events.json"
    registry.write_text(json.dumps({
        "schema_version": 1,
        "players": {
            "2826131": [{
                "startgg_event_id": "1540274",
                "tournament": "Bett-Em-All #2 - MJC Bettembourg",
                "event": "Super Smash Bros Singles",
                "year": 2026,
            }]
        },
    }), encoding="utf-8")

    curated = load_curated_player_events(
        "2826131",
        {"1540274": "S1540274"},
        registry,
    )
    assert curated[0]["year"] == 2026

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
    """)

    events = find_player_events(
        db,
        "2826131",
        {"1540274": "S1540274"},
        curated,
        year=2026,
    )

    assert events == [{
        "eventId": "1540274",
        "event": "Super Smash Bros Singles",
        "tournament": "Bett-Em-All #2 - MJC Bettembourg",
        "supermajor_event_id": "S1540274",
        "year": 2026,
    }]
    db.close()


def test_collect_linked_player_preserves_raw_character_fields(tmp_path):
    class FakeSession:
        pass

    def fake_fetcher(session, event_info, player_id, supermajor_event_id):
        return {
            "startgg_event_id": event_info["eventId"],
            "supermajor_event_id": supermajor_event_id,
            "player": {"player_id": player_id},
            "matches": [{
                "id": "match-1",
                "upset_factor": 2,
                "characters": [{"player_id": player_id, "character": "Young Link"}],
            }],
            "match_count": 1,
        }

    summary = collect_linked_player(
        FakeSession(),
        "2168458",
        "S2168458",
        [{
            "eventId": "101",
            "event": "Singles",
            "tournament": "Tournament A",
            "supermajor_event_id": "S101",
        }],
        output_dir=tmp_path,
        fetcher=fake_fetcher,
        delay=0,
    )

    payload = json.loads((tmp_path / "2168458.json").read_text(encoding="utf-8"))
    assert summary["matches_collected"] == 1
    assert payload["events"][0]["matches"][0]["characters"][0]["character"] == "Young Link"
    assert payload["startgg_player_id"] == "2168458"


def test_exporter_includes_only_verified_supermajor_ids(tmp_path):
    from collectors.export_player_search import export_index

    db_path = tmp_path / "players.sqlite3"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE players(
            player_id TEXT PRIMARY KEY, current_tag TEXT, current_prefix TEXT,
            startgg_user_id TEXT, startgg_user_slug TEXT
        );
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT);
        CREATE TABLE tournaments(tournament_id TEXT, start_at INTEGER);
        INSERT INTO players VALUES ('2168458', 'SUNSET', 'LETZ', '1409462', 'user/aaba517a');
        INSERT INTO players VALUES ('999', 'NEW PLAYER', NULL, NULL, NULL);
    """)
    db.commit()
    db.close()

    links = tmp_path / "links.json"
    links.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "2168458", "supermajor_player_id": "S2168458", "status": "verified"},
            {"startgg_player_id": "999", "supermajor_player_id": "S999", "status": "candidate"},
        ],
    }), encoding="utf-8")
    output = tmp_path / "index.json"

    export_index(
        db_path,
        output,
        profiles_file=tmp_path / "missing-players.json",
        supermajor_links_file=links,
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    by_id = {item["startgg_player_id"]: item for item in payload["players"]}
    assert by_id["2168458"]["supermajor_player_id"] == "S2168458"
    assert by_id["999"]["supermajor_player_id"] == "S999"

    archive = tmp_path / "players" / "SUNSET" / "raw" / "supermajor_2026.json"
    archive.parent.mkdir(parents=True)
    archive.write_text(json.dumps([{
        "startgg_event_id": "101",
        "player": {
            "player_id": "S2168458",
            "characters": ["A1339"],
            "match_wins": 1,
            "match_losses": 0,
        },
        "matches": [{
            "p1_info": {"player_id": "S2168458", "characters": ["A1339"]},
            "p2_info": {"player_id": "S999", "characters": ["A1453"]},
        }],
    }]), encoding="utf-8")

    export_index(
        db_path,
        output,
        profiles_file=tmp_path / "missing-players.json",
        supermajor_links_file=links,
        archives_dir=tmp_path / "players",
        year=2026,
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    sunset = next(item for item in payload["players"] if item["startgg_player_id"] == "2168458")
    assert sunset["supermajor_stats"]["events_collected"] == 1
    assert sunset["supermajor_stats"]["matches_collected"] == 1
    assert sunset["supermajor_stats"]["characters"][0]["name"] == "Young Link"


def test_find_player_events_filters_to_requested_utc_year():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO tournaments VALUES ('2025', 'Tournament 2025', 1735689600);
        INSERT INTO tournaments VALUES ('2026', 'Tournament 2026', 1767225600);
        INSERT INTO events VALUES ('125', '2025', 'Singles');
        INSERT INTO events VALUES ('126', '2026', 'Singles');
        INSERT INTO player_appearances VALUES ('10', '125');
        INSERT INTO player_appearances VALUES ('10', '126');
    """)

    events = find_player_events(
        db, "10", {"125": "S125", "126": "S126"}, year=2026
    )

    assert [item["eventId"] for item in events] == ["126"]
    db.close()


def test_find_player_events_applies_year_filter_to_curated_events():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO tournaments VALUES ('2025', 'Tournament 2025', 1735689600);
        INSERT INTO tournaments VALUES ('2026', 'Tournament 2026', 1767225600);
        INSERT INTO events VALUES ('125', '2025', 'Singles');
        INSERT INTO events VALUES ('126', '2026', 'Singles');
    """)

    curated = [
        {"eventId": "125", "event": "Singles", "tournament": "Tournament 2025", "supermajor_event_id": "S125"},
        {"eventId": "126", "event": "Singles", "tournament": "Tournament 2026", "supermajor_event_id": "S126"},
    ]
    events = find_player_events(
        db, "10", {"125": "S125", "126": "S126"}, curated, year=2026
    )

    assert [item["eventId"] for item in events] == ["126"]
    db.close()



def test_supermajor_id_is_derived_without_manual_profile_value():
    player = Player(
        tag="PLAYER",
        startgg_user_id=123,
        startgg_player_id=456,
    )

    assert resolve_supermajor_player_id(player.startgg_player_id) == "S456"
    assert player.validate_for_supermajor_collection() is True


def test_explicit_supermajor_override_is_preserved():
    assert resolve_supermajor_player_id("456", "CUSTOM-456") == "CUSTOM-456"


def test_supermajor_id_derivation_rejects_non_numeric_startgg_ids():
    with pytest.raises(ValueError, match="Player.id"):
        resolve_supermajor_player_id("not-a-number")


def test_supermajor_index_run_uses_derived_ids_and_verified_overrides(tmp_path, monkeypatch):
    from collectors import supermajor_index

    db_path = tmp_path / "players.sqlite3"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE players(player_id TEXT PRIMARY KEY);
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO players VALUES ('10');
        INSERT INTO players VALUES ('20');
        INSERT INTO players VALUES ('30');
        INSERT INTO tournaments VALUES ('1', 'Tournament', 1767225600);
        INSERT INTO events VALUES ('101', '1', 'Singles');
        INSERT INTO player_appearances VALUES ('10', '101');
        INSERT INTO player_appearances VALUES ('20', '101');
    """)
    db.commit()
    db.close()

    links = tmp_path / "links.json"
    links.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "10", "supermajor_player_id": "CUSTOM10", "status": "verified"},
            {"startgg_player_id": "20", "supermajor_player_id": "IGNORED20", "status": "candidate"},
        ],
    }), encoding="utf-8")

    monkeypatch.setattr(supermajor_index, "load_event_mapping", lambda: {"101": "SM101"})
    plan = supermajor_index.run(
        database=db_path,
        links_file=links,
        output_dir=tmp_path / "out",
        dry_run=True,
    )

    assert {row["startgg_player_id"]: row["supermajor_player_id"] for row in plan} == {
        "10": "CUSTOM10",
        "20": "S20",
    }



def test_supermajor_index_rejects_colliding_derived_and_override_ids(tmp_path, monkeypatch):
    from collectors import supermajor_index

    db_path = tmp_path / "players.sqlite3"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE players(player_id TEXT PRIMARY KEY);
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO players VALUES ('10');
        INSERT INTO players VALUES ('20');
        INSERT INTO tournaments VALUES ('1', 'Tournament', 1767225600);
        INSERT INTO events VALUES ('101', '1', 'Singles');
        INSERT INTO player_appearances VALUES ('20', '101');
    """)
    db.commit()
    db.close()

    links = tmp_path / "links.json"
    links.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "10", "supermajor_player_id": "S20", "status": "verified"},
        ],
    }), encoding="utf-8")

    monkeypatch.setattr(supermajor_index, "load_event_mapping", lambda: {"101": "SM101"})
    with pytest.raises(SupermajorLinkError, match="same Supermajor player ID"):
        supermajor_index.run(
            database=db_path,
            links_file=links,
            output_dir=tmp_path / "out",
            dry_run=True,
        )



def test_exporter_rejects_collision_between_derived_and_verified_supermajor_ids(tmp_path):
    from collectors.export_player_search import export_index

    db_path = tmp_path / "players.sqlite3"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE players(
            player_id TEXT PRIMARY KEY, current_tag TEXT, current_prefix TEXT,
            startgg_user_id TEXT, startgg_user_slug TEXT
        );
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT);
        CREATE TABLE tournaments(tournament_id TEXT, start_at INTEGER);
        INSERT INTO players VALUES ('10', 'PLAYER10', NULL, NULL, NULL);
        INSERT INTO players VALUES ('20', 'PLAYER20', NULL, NULL, NULL);
    """)
    db.commit()
    db.close()

    links = tmp_path / "links.json"
    links.write_text(json.dumps({
        "schema_version": 1,
        "players": [
            {"startgg_player_id": "20", "supermajor_player_id": "S10", "status": "verified"},
        ],
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="assigned to both Start.gg players"):
        export_index(
            db_path,
            tmp_path / "index.json",
            profiles_file=tmp_path / "missing-players.json",
            supermajor_links_file=links,
            archives_dir=tmp_path / "missing-archives",
        )


def test_run_includes_mapped_events_from_fresh_player_archive(tmp_path, monkeypatch):
    from collectors import supermajor_index

    db_path = tmp_path / "players.sqlite3"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE players(player_id TEXT PRIMARY KEY);
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT, start_at INTEGER);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO players VALUES ('3801325');
    """)
    db.commit()
    db.close()

    links = tmp_path / "links.json"
    links.write_text(json.dumps({"schema_version": 1, "players": []}), encoding="utf-8")
    archive = tmp_path / "event_entrants_2026.json"
    archive.write_text(json.dumps([
        {"eventId": "1540274", "tournament": "Bett-Em-All #2", "event": "Singles"},
        {"eventId": "9999999", "tournament": "Unmapped event", "event": "Singles"},
    ]), encoding="utf-8")

    monkeypatch.setattr(supermajor_index, "load_event_mapping", lambda: {
        "1540274": "S1540274", "1513677": "S1513677"
    })
    plan = supermajor_index.run(
        database=db_path,
        links_file=links,
        player_id="3801325",
        year=2026,
        player_archive=archive,
        dry_run=True,
    )

    assert plan == [{
        "startgg_player_id": "3801325",
        "supermajor_player_id": "S3801325",
        "mapped_events": 2,
    }]



def test_collect_linked_player_retries_transient_http_errors(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import requests
    from collectors import supermajor_index

    monkeypatch.setattr(supermajor_index.time, "sleep", lambda _seconds: None)
    calls = []

    def flaky_fetcher(session, event_info, player_id, supermajor_event_id):
        calls.append(1)
        if len(calls) < 3:
            response = SimpleNamespace(status_code=500)
            raise requests.HTTPError("server error", response=response)
        return {
            "startgg_event_id": event_info["eventId"],
            "supermajor_event_id": supermajor_event_id,
            "matches": [{"id": "match-1"}],
            "match_count": 1,
        }

    summary = collect_linked_player(
        object(),
        "3149867",
        "S3149867",
        [{
            "eventId": "101",
            "event": "Singles",
            "tournament": "Tournament A",
            "supermajor_event_id": "S101",
        }],
        output_dir=tmp_path,
        fetcher=flaky_fetcher,
        delay=0,
    )

    assert len(calls) == 3
    assert summary["events_collected"] == 1
    assert summary["errors"] == 0


def test_collect_linked_player_does_not_retry_permanent_http_errors(tmp_path):
    from types import SimpleNamespace
    import requests

    calls = []

    def failing_fetcher(session, event_info, player_id, supermajor_event_id):
        calls.append(1)
        raise requests.HTTPError(
            "bad request",
            response=SimpleNamespace(status_code=400),
        )

    summary = collect_linked_player(
        object(),
        "3149867",
        "S3149867",
        [{
            "eventId": "101",
            "event": "Singles",
            "tournament": "Tournament A",
            "supermajor_event_id": "S101",
        }],
        output_dir=tmp_path,
        fetcher=failing_fetcher,
        delay=0,
    )

    assert len(calls) == 1
    assert summary["events_collected"] == 0
    assert summary["errors"] == 1
