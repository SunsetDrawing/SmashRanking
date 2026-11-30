import sqlite3

import pytest

from collectors.player_index import (
    EVENT_ENTRANTS_QUERY,
    StartGGClient,
    StartGGError,
    collect_index,
    open_database,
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
        "page": 1, "perPage": 25, "videogameId": "1386"
    }
    assert "videogameIds" in session.calls[0]["query"]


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
