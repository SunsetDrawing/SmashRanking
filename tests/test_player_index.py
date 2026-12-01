import sqlite3

import pytest

from collectors.player_index import (
    EVENT_ENTRANTS_QUERY,
    StartGGClient,
    StartGGError,
    collect_index,
    open_database,
    prune_non_past_tournaments,
    upsert_participant,
    upsert_tournament,
)


class FakeResponse:
    def __init__(self, payload, status_code=200, headers=None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.headers = {}
        self.responses = list(responses)
        self.calls = []

    def post(self, url, json, timeout):
        self.calls.append(json)
        item = self.responses.pop(0)
        return item if isinstance(item, FakeResponse) else FakeResponse(item)


def test_tournament_query_is_game_scoped_and_paginated():
    session = FakeSession([
        {"data": {"tournaments": {
            "pageInfo": {"totalPages": 2},
            "nodes": [{"id": 10, "name": "First", "events": []}],
        }}},
        {"data": {"tournaments": {
            "pageInfo": {"totalPages": 2},
            "nodes": [{"id": 11, "name": "Second", "events": []}],
        }}},
    ])
    client = StartGGClient("test-token", session=session, request_interval=0)

    tournaments = list(client.iter_tournaments(per_page=25))

    assert [item["id"] for item in tournaments] == [10, 11]
    assert session.calls[0]["variables"] == {
        "page": 1, "perPage": 25, "videogameId": "1386", "countryCode": None
    }
    assert "videogameIds" in session.calls[0]["query"]
    assert "past: true" in session.calls[0]["query"]
    assert "entrantSizeMin" in session.calls[0]["query"]
    assert "numEntrants" in session.calls[0]["query"]
    assert 'sortBy: "endAt desc"' in session.calls[0]["query"]


def test_event_participants_are_paginated_and_include_player_identity():
    session = FakeSession([
        {"data": {"event": {
            "id": 99, "name": "Ultimate Singles",
            "entrants": {
                "pageInfo": {"totalPages": 2},
                "nodes": [{
                    "id": 1001,
                    "participants": [{"id": 2001, "gamerTag": "Alpha"}],
                }],
            },
        }}},
        {"data": {"event": {
            "id": 99, "name": "Ultimate Singles",
            "entrants": {
                "pageInfo": {"totalPages": 2},
                "nodes": [{
                    "id": 1002,
                    "participants": [{"id": 2002, "gamerTag": "Beta"}],
                }],
            },
        }}},
    ])
    client = StartGGClient("test-token", session=session, request_interval=0)

    records = list(client.iter_event_participants(99, per_page=1))

    assert len(records) == 2
    assert records[0][2] == 1
    assert records[1][2] == 2
    assert session.calls[1]["variables"]["page"] == 2
    assert "player" in EVENT_ENTRANTS_QUERY


def test_upsert_player_identity_and_appearance_is_idempotent(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")
    upsert_tournament(db, {
        "id": 1, "name": "Local Weekly", "slug": "local-weekly",
        "events": [{"id": 99, "name": "Ultimate Singles"}],
    })
    record = {
        "entrant": {"id": 1001},
        "participant": {
            "id": 2001, "gamerTag": "OldTag", "prefix": "ABC",
            "player": {
                "id": 3001, "gamerTag": "CurrentTag", "prefix": "XYZ",
            },
            "user": {"id": 4001, "slug": "user/example"},
        },
    }

    assert upsert_participant(db, "99", record) == (True, False)
    assert upsert_participant(db, "99", record) == (True, False)
    db.commit()

    assert db.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM player_appearances").fetchone()[0] == 1
    player = db.execute("SELECT * FROM players WHERE player_id='3001'").fetchone()
    assert player["current_tag"] == "CurrentTag"
    assert player["startgg_user_id"] == "4001"
    db.close()


def test_unlinked_participant_is_preserved_without_fake_player_id(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")
    upsert_tournament(db, {
        "id": 1, "name": "Event", "events": [{"id": 99, "name": "Singles"}]
    })
    record = {
        "entrant": {"id": 1001},
        "participant": {"id": 2001, "gamerTag": "Unlinked", "prefix": "TAG"},
    }

    assert upsert_participant(db, "99", record) == (True, True)
    db.commit()

    assert db.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 0
    unresolved = db.execute(
        "SELECT * FROM unresolved_participants"
    ).fetchone()
    assert unresolved["event_tag"] == "Unlinked"
    db.close()


def test_missing_token_is_rejected():
    with pytest.raises(ValueError, match="STARTGG_TOKEN"):
        StartGGClient("")


def test_graphql_errors_are_not_silently_ignored():
    client = StartGGClient(
        "test-token",
        session=FakeSession([{"errors": [{"message": "bad query"}]}]),
        request_interval=0,
    )
    with pytest.raises(StartGGError, match="bad query"):
        client.execute("query { invalid }", {})



class FakeIndexClient:
    def __init__(self, player_ids):
        self.player_ids = list(player_ids)

    def iter_tournaments(self, per_page, max_tournaments, country_code=None):
        yield {
            "id": 1,
            "name": "Test tournament",
            "startAt": 1793404800,
            "endAt": 1793404800,
            "events": [{"id": 99, "name": "Ultimate Singles"}],
        }

    def iter_event_participants(self, event_id, per_page):
        for index, player_id in enumerate(self.player_ids, start=1):
            yield (
                {"id": event_id, "name": "Ultimate Singles"},
                {
                    "entrant": {"id": 5000 + index},
                    "participant": {
                        "id": 6000 + index,
                        "gamerTag": f"Player{player_id}",
                        "player": {"id": player_id, "gamerTag": f"Player{player_id}"},
                    },
                },
                1,
            )


def test_collection_reports_new_players_existing_appearances_and_coverage(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")

    first = collect_index(FakeIndexClient([3001]), db)
    assert first.distinct_players_total == 1
    assert first.new_players_this_run == 1
    assert first.previously_known_appearances == 0
    assert first.coverage_start == "2026-10-31"
    assert first.coverage_end == "2026-10-31"

    second = collect_index(FakeIndexClient([3001, 3002]), db)
    assert second.distinct_players_total == 2
    assert second.new_players_this_run == 1
    assert second.previously_known_appearances == 1
    assert second.linked_players_seen == 2

    db.close()


def test_prune_removes_future_tournaments_events_and_orphaned_players(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")
    upsert_tournament(db, {
        "id": 1,
        "name": "Future test event",
        "startAt": 2147483647,
        "endAt": 2147483647,
        "events": [{"id": 99, "name": "Ultimate Singles"}],
    })
    upsert_participant(db, "99", {
        "entrant": {"id": 1001},
        "participant": {
            "id": 2001,
            "gamerTag": "FuturePlayer",
            "player": {"id": 3001, "gamerTag": "FuturePlayer"},
        },
    })
    db.commit()

    removed = prune_non_past_tournaments(db, 1798761600)

    assert removed == 1
    assert db.execute("SELECT COUNT(*) FROM tournaments").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM player_appearances").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 0
    db.close()



def test_event_size_metadata_is_stored_and_refreshed(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")
    upsert_tournament(db, {
        "id": 1, "name": "Local Weekly",
        "events": [{
            "id": 99, "name": "Open Bracket",
            "numEntrants": 32, "entrantSizeMin": 1,
        }],
    })
    row = db.execute(
        "SELECT num_entrants, entrant_size_min FROM events WHERE event_id='99'"
    ).fetchone()
    assert row["num_entrants"] == 32
    assert row["entrant_size_min"] == 1

    upsert_tournament(db, {
        "id": 1, "name": "Local Weekly",
        "events": [{
            "id": 99, "name": "Open Bracket",
            "numEntrants": 12, "entrantSizeMin": 2,
        }],
    })
    row = db.execute(
        "SELECT num_entrants, entrant_size_min FROM events WHERE event_id='99'"
    ).fetchone()
    assert row["num_entrants"] == 12
    assert row["entrant_size_min"] == 2
    db.close()


def test_legacy_event_table_gets_metadata_columns(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    legacy = sqlite3.connect(path)
    legacy.executescript("""
        CREATE TABLE tournaments (
            tournament_id TEXT PRIMARY KEY, name TEXT NOT NULL, slug TEXT,
            start_at INTEGER, end_at INTEGER, indexed_at TEXT NOT NULL
        );
        CREATE TABLE events (
            event_id TEXT PRIMARY KEY,
            tournament_id TEXT NOT NULL REFERENCES tournaments(tournament_id),
            name TEXT NOT NULL, indexed_at TEXT NOT NULL
        );
    """)
    legacy.close()

    db = open_database(path)
    columns = {row["name"] for row in db.execute("PRAGMA table_info(events)")}
    assert {"num_entrants", "entrant_size_min"}.issubset(columns)
    db.close()


def test_public_search_export_contains_linked_players_only(tmp_path):
    import json
    from collectors.export_player_search import export_index
    from collectors.player_index import open_database, upsert_tournament, upsert_participant

    db_path = tmp_path / "players.sqlite3"
    db = open_database(db_path)
    upsert_tournament(db, {
        "id": 1, "name": "Weekly", "startAt": 1793404800, "endAt": 1793404800,
        "events": [{"id": 99, "name": "Ultimate Singles"}],
    })
    upsert_participant(db, "99", {
        "entrant": {"id": 10},
        "participant": {
            "id": 20, "gamerTag": "HistoricalTag",
            "player": {"id": 30, "gamerTag": "CurrentTag", "prefix": "ABC"},
            "user": {"id": 40, "slug": "user/example"},
        },
    })
    upsert_participant(db, "99", {
        "entrant": {"id": 11},
        "participant": {"id": 21, "gamerTag": "Unlinked"},
    })
    db.commit()
    db.close()

    empty_profiles = tmp_path / "players.json"
    empty_profiles.write_text('{"players": []}', encoding="utf-8")
    output = tmp_path / "public" / "player-index.json"
    assert export_index(db_path, output, empty_profiles) == 1
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["count"] == 1
    assert payload["players"][0]["tag"] == "CurrentTag"
    assert payload["players"][0]["startgg_player_id"] == "30"
    assert payload["players"][0]["startgg_user_id"] == "40"
    assert payload["players"][0]["startgg_profile_url"] == "https://www.start.gg/user/example"
    assert payload["players"][0]["event_count"] == 1
    assert "Unlinked" not in output.read_text(encoding="utf-8")


def test_public_search_export_requires_existing_database(tmp_path):
    from collectors.export_player_search import export_index
    with pytest.raises(FileNotFoundError):
        export_index(tmp_path / "missing.sqlite3", tmp_path / "index.json")


def test_public_search_export_includes_configured_roster_without_tournament_appearances(tmp_path):
    import json
    from collectors.export_player_search import export_index
    from collectors.player_index import open_database

    db_path = tmp_path / "players.sqlite3"
    db = open_database(db_path)
    db.close()
    profiles = tmp_path / "players.json"
    profiles.write_text(json.dumps({"players": [{
        "tag": "SUNSET", "prefix": "LETZ", "startgg_user_id": 1409462,
        "startgg_player_id": 2168458,
        "startgg_profile_url": "https://www.start.gg/user/aaba517a",
        "main_character": "Young Link", "enabled": True,
    }]}), encoding="utf-8")

    output = tmp_path / "public" / "player-index.json"
    assert export_index(db_path, output, profiles) == 1
    payload = json.loads(output.read_text(encoding="utf-8"))
    player = payload["players"][0]
    assert player["tag"] == "SUNSET"
    assert player["prefix"] == "LETZ"
    assert player["startgg_player_id"] == "2168458"
    assert player["event_count"] == 0
    assert player["source"] == "configured_roster"
    assert player["main_character"] == "Young Link"



def test_tournament_query_supports_country_code_filter():
    session = FakeSession([{"data": {"tournaments": {
        "pageInfo": {"totalPages": 1},
        "nodes": [{
            "id": 10, "name": "French Weekly", "countryCode": "FR",
            "startAt": 1793404800, "endAt": 1793404800, "events": [],
        }],
    }}}])
    client = StartGGClient("test-token", session=session, request_interval=0)

    tournaments = list(client.iter_tournaments(country_code="fr"))

    assert len(tournaments) == 1
    assert tournaments[0]["countryCode"] == "FR"
    assert session.calls[0]["variables"]["countryCode"] == "FR"
    assert "countryCode: $countryCode" in session.calls[0]["query"]


def test_tournament_country_code_is_persisted_and_migrated(tmp_path):
    db = open_database(tmp_path / "players.sqlite3")
    upsert_tournament(db, {
        "id": 1, "name": "French Weekly", "countryCode": "FR",
        "startAt": 1793404800, "endAt": 1793404800, "events": [],
    })
    row = db.execute(
        "SELECT country_code FROM tournaments WHERE tournament_id='1'"
    ).fetchone()
    assert row["country_code"] == "FR"

    upsert_tournament(db, {
        "id": 1, "name": "French Weekly", "countryCode": None,
        "startAt": 1793404800, "endAt": 1793404800, "events": [],
    })
    row = db.execute(
        "SELECT country_code FROM tournaments WHERE tournament_id='1'"
    ).fetchone()
    assert row["country_code"] == "FR"
    db.close()
