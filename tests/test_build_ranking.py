import json

import pytest

from ranking.build_ranking import build_ranking


def write_json(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_build_ranking_uses_only_explicit_player_files(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "100",
        "event": "Singles",
        "tournament": "Local",
        "numEntrants": 34,
        "placement": 1,
        "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "100",
        "event": {
            "online": False,
            "defacto_tier": {"tier": "D"},
            "num_entrants": 34,
        },
        "player": {"placement": 1},
        "matches": [{"upset_factor": 2}, {"upset_factor": 1}],
    }])

    results = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        ranking_json_file=tmp_path / "ranking.json",
        ranking_csv_file=tmp_path / "ranking.csv",
        export=True,
    )

    assert len(results) == 1
    assert results[0]["event_id"] == "100"
    assert results[0]["placement_score"] == 41.25
    assert results[0]["qualifying_uf_values"] == [2]
    assert results[0]["uf_points"] == 20
    assert results[0]["total_score"] == 61.25
    assert (tmp_path / "ranking.json").is_file()
    assert (tmp_path / "ranking.csv").is_file()


def test_build_ranking_rejects_duplicate_startgg_event_ids(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [
        {"eventId": "100", "event": "Singles", "tournament": "A"},
        {"eventId": "100", "event": "Singles", "tournament": "B"},
    ])
    supermajor = write_json(tmp_path / "supermajor.json", [])

    with pytest.raises(ValueError, match="Duplicate Start.gg event IDs"):
        build_ranking(
            startgg_file=startgg,
            supermajor_file=supermajor,
            export=False,
        )


def test_build_ranking_rejects_duplicate_supermajor_event_ids(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [])
    supermajor = write_json(tmp_path / "supermajor.json", [
        {"startgg_event_id": "100"},
        {"startgg_event_id": "100"},
    ])

    with pytest.raises(ValueError, match="Duplicate Supermajor event IDs"):
        build_ranking(
            startgg_file=startgg,
            supermajor_file=supermajor,
            export=False,
        )
