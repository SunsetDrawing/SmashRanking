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


@pytest.mark.parametrize(
    ("startgg_count", "supermajor_count", "expected_count", "expected_source"),
    [
        (120, 100, 100, "minimum_both"),
        (100, 120, 100, "minimum_both"),
        (100, None, 100, "startgg_only"),
        (None, 100, 100, "supermajor_only"),
        (None, None, None, "missing"),
    ],
)
def test_build_ranking_uses_conservative_participant_count(
    tmp_path,
    startgg_count,
    supermajor_count,
    expected_count,
    expected_source,
):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "200",
        "event": "Singles",
        "tournament": "Test",
        "numEntrants": startgg_count,
        "placement": 10,
        "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "200",
        "event": {
            "online": False,
            "defacto_tier": {"tier": "D"},
            "num_entrants": supermajor_count,
        },
        "player": {"placement": 10},
        "matches": [],
    }])

    result = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        export=False,
    )[0]

    assert result["participants_startgg"] == startgg_count
    assert result["participants_supermajor"] == supermajor_count
    assert result["participants_used"] == expected_count
    assert result["participants_source"] == expected_source

    if startgg_count is not None and supermajor_count is not None:
        assert result["participants_delta"] == startgg_count - supermajor_count
    else:
        assert result["participants_delta"] is None

    if expected_count is not None:
        assert result["base_placement_points"] == expected_count - 10
        assert result["placement_score"] == (expected_count - 10) * 1.25
    else:
        assert result["base_placement_points"] is None
        assert result["placement_score"] is None


def test_build_ranking_keeps_source_discrepancy_anomaly_with_minimum_count(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "201",
        "event": "Singles",
        "tournament": "Test",
        "numEntrants": 120,
        "placement": 10,
        "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "201",
        "event": {
            "online": False,
            "defacto_tier": {"tier": "D"},
            "num_entrants": 100,
        },
        "player": {"placement": 10},
        "matches": [],
    }])

    result = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        export=False,
    )[0]

    assert result["participants_used"] == 100
    assert result["participants_delta"] == 20
    assert "NOMBRE_PARTICIPANTS_DIFFERENT" in result["anomalies"]



def test_build_ranking_ignores_preview_match_upsets(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "300", "event": "Singles", "tournament": "Test",
        "numEntrants": 100, "placement": 10, "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "300",
        "event": {
            "online": False, "defacto_tier": {"tier": "D"},
            "num_entrants": 100, "event_status": "COMPLETE",
            "is_complete": True,
        },
        "player": {"placement": 10},
        "matches": [
            {"upset_factor": 4, "match_status": "COMPLETE"},
            {"upset_factor": 8, "match_status": "PREVIEW"},
        ],
    }])
    result = build_ranking(
        startgg_file=startgg, supermajor_file=supermajor, export=False,
    )[0]
    assert result["qualifying_uf_values"] == [4]
    assert result["uf_points"] == 40
    assert result["completed_match_count"] == 1


def test_build_ranking_does_not_score_incomplete_supermajor_event(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "301", "event": "Singles", "tournament": "Test",
        "numEntrants": 100, "placement": 10, "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "301",
        "event": {
            "online": False, "defacto_tier": {"tier": "D"},
            "num_entrants": 100, "event_status": "LIVE",
            "is_complete": False,
        },
        "player": {"placement": 10},
        "matches": [{"upset_factor": 5, "match_status": "PREVIEW"}],
    }])
    result = build_ranking(
        startgg_file=startgg, supermajor_file=supermajor, export=False,
    )[0]
    assert result["total_score"] is None
    assert result["placement_score"] is None
    assert result["uf_points"] == 0
    assert result["ranking_position"] is None
    assert "EVENT_NOT_COMPLETE" in result["anomalies"]


@pytest.mark.parametrize(
    ("event_name", "teams_format"),
    [
        ("Ultimate Doubles", None),
        ("Smash Ultimate 2v2", None),
        ("Randubs 11:00 AM", None),
        ("Singles", "DOUBLES"),
    ],
)
def test_build_ranking_excludes_doubles_from_individual_ranking(
    tmp_path, event_name, teams_format,
):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "400", "event": event_name, "tournament": "Test",
        "numEntrants": 100, "placement": 1, "isOnline": False,
    }])
    event_data = {
        "online": False, "defacto_tier": {"tier": "C"},
        "num_entrants": 100, "event_status": "COMPLETE",
        "is_complete": True,
    }
    if teams_format is not None:
        event_data["teams_format"] = teams_format
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "400",
        "event": event_data,
        "player": {"placement": 1},
        "matches": [{"upset_factor": 5, "match_status": "COMPLETE"}],
    }])

    result = build_ranking(
        startgg_file=startgg, supermajor_file=supermajor, export=False,
    )[0]

    assert result["classification"] == "EXCLUDED_DOUBLES"
    assert result["excluded"] is True
    assert result["placement_score"] == 0
    assert result["uf_points"] == 0
    assert result["total_score"] == 0
    assert result["ranking_position"] is None


def test_build_ranking_keeps_singles_events_eligible(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "401", "event": "Ultimate Singles", "tournament": "Test",
        "numEntrants": 100, "placement": 1, "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "401",
        "event": {
            "online": False, "defacto_tier": {"tier": "C"},
            "num_entrants": 100, "event_status": "COMPLETE",
            "is_complete": True, "teams_format": "SINGLES",
        },
        "player": {"placement": 1},
        "matches": [],
    }])

    result = build_ranking(
        startgg_file=startgg, supermajor_file=supermajor, export=False,
    )[0]

    assert result["classification"] == "STANDARD"
    assert result["excluded"] is False
    assert result["total_score"] == 148.5

def test_build_ranking_falls_back_to_supermajor_placement_when_startgg_missing(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "202",
        "event": "Singles",
        "tournament": "Test",
        "numEntrants": None,
        "placement": None,
        "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "202",
        "event": {
            "online": False,
            "defacto_tier": {"tier": "D"},
            "num_entrants": 100,
            "event_status": "COMPLETE",
            "is_complete": True,
        },
        "player": {"placement": 10},
        "matches": [],
    }])

    result = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        export=False,
    )[0]

    assert result["placement_startgg"] is None
    assert result["placement_supermajor"] == 10
    assert result["placement_used"] == 10
    assert result["placement_source"] == "supermajor_only"
    assert result["participants_source"] == "supermajor_only"
    assert result["base_placement_points"] == 90
    assert result["placement_score"] == 112.5


def test_build_ranking_keeps_startgg_placement_authoritative(tmp_path):
    startgg = write_json(tmp_path / "startgg.json", [{
        "eventId": "203",
        "event": "Singles",
        "tournament": "Test",
        "numEntrants": 100,
        "placement": 8,
        "isOnline": False,
    }])
    supermajor = write_json(tmp_path / "supermajor.json", [{
        "startgg_event_id": "203",
        "event": {
            "online": False,
            "defacto_tier": {"tier": "D"},
            "num_entrants": 100,
            "event_status": "COMPLETE",
            "is_complete": True,
        },
        "player": {"placement": 10},
        "matches": [],
    }])

    result = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        export=False,
    )[0]

    assert result["placement_used"] == 8
    assert result["placement_source"] == "startgg_only"
    assert "PLACEMENT_DIFFERENT" in result["anomalies"]
    assert result["base_placement_points"] == 92

