import json

import pytest

from collectors.supermajor_profile import load_character_names, summarize_player_events


def test_summarize_supermajor_events_counts_matches_and_character_sets():
    events = [
        {
            "startgg_event_id": "101",
            "player": {
                "player_id": "S123",
                "characters": ["A1339", "A1795"],
                "match_wins": 2,
                "match_losses": 1,
            },
            "matches": [
                {
                    "p1_info": {"player_id": "S123", "characters": ["A1339"]},
                    "p2_info": {"player_id": "S456", "characters": ["A1453"]},
                },
                {
                    "p1_info": {"player_id": "S456", "characters": ["A1453"]},
                    "p2_info": {"player_id": "S123", "characters": ["A1795"]},
                },
                {
                    "p1_info": {"player_id": "S123", "characters": ["A1339", "A1795"]},
                    "p2_info": {"player_id": "S456", "characters": ["A1453"]},
                },
                {
                    "winner_player_id": "S777",
                    "loser_player_id": "S888",
                    "p1_info": {"player_id": "S777", "characters": ["A1275"]},
                    "p2_info": {"player_id": "S888", "characters": ["A1296"]},
                },
            ],
        }
    ]

    summary = summarize_player_events(
        events,
        expected_player_id="S123",
        character_names={"A1339": "Young Link", "A1795": "Aegis"},
    )

    assert summary["events_collected"] == 1
    assert summary["matches_collected"] == 3
    assert summary["match_wins"] == 2
    assert summary["match_losses"] == 1
    assert summary["characters"] == [
        {"id": "A1795", "name": "Aegis", "event_count": 1, "set_count": 2},
        {"id": "A1339", "name": "Young Link", "event_count": 1, "set_count": 2},
    ]


def test_summarize_rejects_archive_for_another_player():
    with pytest.raises(ValueError, match="expected 'S123'"):
        summarize_player_events(
            [{"player": {"player_id": "S999"}, "matches": []}],
            expected_player_id="S123",
        )


def test_summarize_rejects_duplicate_event_ids():
    event = {
        "startgg_event_id": "101",
        "player": {"player_id": "S123"},
        "matches": [],
    }
    with pytest.raises(ValueError, match="Duplicate Supermajor event"):
        summarize_player_events([event, dict(event)], expected_player_id="S123")


def test_character_map_contains_verified_ultimate_character_ids():
    names = load_character_names()
    assert names["A1339"] == "Young Link"
    assert names["A1453"] == "Joker"
    assert names["A1795"] == "Aegis"

def test_load_player_summary_skips_archive_for_colliding_tag(tmp_path):
    from collectors.supermajor_profile import load_player_summary

    raw = tmp_path / "Dandelion" / "raw"
    raw.mkdir(parents=True)
    (raw / "supermajor_2026.json").write_text(
        json.dumps([
            {"player": {"player_id": "S3149867", "match_wins": 1}, "matches": []}
        ]),
        encoding="utf-8",
    )

    summary = load_player_summary(
        player_tag="Dandelion",
        startgg_player_id="517358",
        supermajor_player_id="S517358",
        year=2026,
        archives_dir=tmp_path,
    )

    assert summary is None


def test_load_player_summary_keeps_matching_archive(tmp_path):
    from collectors.supermajor_profile import load_player_summary

    raw = tmp_path / "Dandelion" / "raw"
    raw.mkdir(parents=True)
    (raw / "supermajor_2026.json").write_text(
        json.dumps([
            {"player": {"player_id": "S3149867", "match_wins": 1}, "matches": []}
        ]),
        encoding="utf-8",
    )

    summary = load_player_summary(
        player_tag="Dandelion",
        startgg_player_id="3149867",
        supermajor_player_id="S3149867",
        year=2026,
        archives_dir=tmp_path,
    )

    assert summary["match_wins"] == 1
