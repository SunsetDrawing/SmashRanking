import json
import sqlite3

from collectors.verify_supermajor_player_ids import (
    build_verification_targets,
    candidate_supermajor_id,
    verify_one,
    write_reports,
)


def test_candidate_supermajor_id_prefixes_startgg_player_id():
    assert candidate_supermajor_id("2168458") == "S2168458"
    assert candidate_supermajor_id(6122) == "S6122"


def test_candidate_supermajor_id_rejects_non_numeric_values():
    import pytest
    with pytest.raises(ValueError):
        candidate_supermajor_id("player-12")


def test_build_verification_targets_uses_one_known_mapped_event():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE players(player_id TEXT, current_tag TEXT, current_prefix TEXT);
        CREATE TABLE tournaments(tournament_id TEXT, name TEXT);
        CREATE TABLE events(event_id TEXT, tournament_id TEXT, name TEXT);
        CREATE TABLE player_appearances(player_id TEXT, event_id TEXT);
        INSERT INTO players VALUES ('12', 'PLAYER', 'ABC');
        INSERT INTO players VALUES ('13', 'NO EVENT', NULL);
        INSERT INTO tournaments VALUES ('1', 'Tournament');
        INSERT INTO events VALUES ('101', '1', 'Singles');
        INSERT INTO player_appearances VALUES ('12', '101');
    """)

    targets = build_verification_targets(db, {"101": "S101"})
    assert targets[0]["candidate_supermajor_player_id"] == "S12"
    assert targets[0]["event"]["supermajor_event_id"] == "S101"
    assert targets[0]["mapped_events_available"] == 1
    assert targets[1]["event"] is None
    db.close()


def test_verify_one_marks_exact_identity_success():
    target = {
        "startgg_player_id": "12",
        "tag": "PLAYER",
        "prefix": None,
        "candidate_supermajor_player_id": "S12",
        "mapped_events_available": 1,
        "event": {
            "eventId": "101",
            "event": "Singles",
            "tournament": "Tournament",
            "supermajor_event_id": "S101",
        },
    }

    def fake_fetcher(**kwargs):
        assert kwargs["player_id"] == "S12"
        return {"player": {"player_id": "S12"}}

    assert verify_one(object(), target, fake_fetcher)["status"] == "verified"


def test_verify_one_marks_mismatched_player_as_rejected():
    target = {
        "startgg_player_id": "12",
        "tag": "PLAYER",
        "prefix": None,
        "candidate_supermajor_player_id": "S12",
        "mapped_events_available": 1,
        "event": {
            "eventId": "101",
            "event": "Singles",
            "tournament": "Tournament",
            "supermajor_event_id": "S101",
        },
    }

    def fake_fetcher(**kwargs):
        raise RuntimeError("Joueur inattendu : S999")

    assert verify_one(object(), target, fake_fetcher)["status"] == "rejected_identity_mismatch"


def test_verify_one_marks_missing_event_as_untestable():
    target = {
        "startgg_player_id": "13",
        "tag": "NO EVENT",
        "prefix": None,
        "candidate_supermajor_player_id": "S13",
        "mapped_events_available": 0,
        "event": None,
    }
    assert verify_one(object(), target)["status"] == "untestable_no_mapped_event"



def test_write_reports_includes_optional_registry_fields_in_csv(tmp_path):
    rows = [
        {
            "startgg_player_id": "12",
            "candidate_supermajor_player_id": "S12",
            "status": "verified",
            "existing_verified_supermajor_id": "S12",
            "existing_link_matches_candidate": True,
        },
        {
            "startgg_player_id": "13",
            "candidate_supermajor_player_id": "S13",
            "status": "verified",
        },
    ]

    _, csv_path = write_reports(rows, tmp_path)
    import csv
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        records = list(csv.DictReader(file))

    assert records[0]["existing_verified_supermajor_id"] == "S12"
    assert records[1]["existing_verified_supermajor_id"] == ""
