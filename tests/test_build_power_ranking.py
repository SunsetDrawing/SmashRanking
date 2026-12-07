import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ranking import build_power_ranking as module


def test_collective_ranking_aggregates_individual_scores_and_handles_ties(tmp_path, monkeypatch):
    paths = {}
    for tag in ("SUNSET", "Glutonny"):
        startgg = tmp_path / f"{tag}-startgg.json"
        supermajor = tmp_path / f"{tag}-supermajor.json"
        startgg.write_text("[]", encoding="utf-8")
        supermajor.write_text("[]", encoding="utf-8")
        paths[tag] = SimpleNamespace(event_entrants=startgg, supermajor=supermajor)

    monkeypatch.setattr(module, "get_player_paths", lambda tag, year: paths[tag])

    def fake_build_ranking(**kwargs):
        tag = Path(kwargs["startgg_file"]).name.split("-")[0]
        score = 120 if tag == "SUNSET" else 120
        return [
            {
                "event_id": "1",
                "tournament": "Test",
                "event": "Singles",
                "excluded": False,
                "total_score": score,
                "placement_score": score - 20,
                "uf_points": 20,
                "anomalies": [],
            },
            {
                "event_id": "2",
                "tournament": "Other",
                "event": "Ladder",
                "excluded": True,
                "total_score": 0,
                "placement_score": 0,
                "uf_points": 0,
                "anomalies": ["FORMAT"],
            },
            {
                "event_id": "3",
                "tournament": "Missing",
                "event": "Singles",
                "excluded": False,
                "total_score": None,
                "placement_score": None,
                "uf_points": 0,
                "anomalies": ["SUPERMAJOR_ABSENT"],
            },
        ]

    monkeypatch.setattr(module, "build_ranking", fake_build_ranking)

    result = module.build_power_ranking(["SUNSET", "Glutonny"], 2026)

    assert result["ranking_type"] == "power_ranking"
    assert result["players_count"] == 2
    assert [player["position"] for player in result["players"]] == [1, 1]
    assert [player["tag"] for player in result["players"]] == ["Glutonny", "SUNSET"]
    assert result["players"][0]["total_score"] == 120
    assert result["players"][0]["placement_points"] == 100
    assert result["players"][0]["uf_points"] == 20
    assert result["players"][0]["events_scored"] == 1
    assert result["players"][0]["events_excluded"] == 1
    assert result["players"][0]["events_unscored"] == 1
    assert result["players"][0]["anomaly_count"] == 2


def test_collective_ranking_requires_two_players():
    with pytest.raises(ValueError, match="au moins deux joueurs"):
        module.build_power_ranking(["SUNSET"], 2026)


def test_collective_ranking_rejects_duplicate_tags():
    with pytest.raises(ValueError, match="tags en double"):
        module.build_power_ranking(["SUNSET", "sunset"], 2026)


def test_collective_ranking_reports_missing_player_archives(tmp_path, monkeypatch):
    paths = SimpleNamespace(
        event_entrants=tmp_path / "missing-startgg.json",
        supermajor=tmp_path / "missing-supermajor.json",
    )
    monkeypatch.setattr(module, "get_player_paths", lambda tag, year: paths)

    with pytest.raises(FileNotFoundError) as error:
        module.build_power_ranking(["SUNSET", "Glutonny"], 2026)

    assert len(error.value.args[0]) == 2
    assert error.value.args[0][0]["tag"] == "SUNSET"



def test_collective_ranking_marks_partial_archives_and_requires_consent(tmp_path, monkeypatch):
    paths = {}
    for tag in ("SUNSET", "Glutonny"):
        startgg = tmp_path / f"{tag}-startgg.json"
        supermajor = tmp_path / f"{tag}-supermajor.json"
        manifest = tmp_path / f"{tag}-manifest.json"
        startgg.write_text("[]", encoding="utf-8")
        supermajor.write_text("[]", encoding="utf-8")
        paths[tag] = SimpleNamespace(
            event_entrants=startgg,
            supermajor=supermajor,
            archive_manifest=manifest,
        )
    paths["SUNSET"].archive_manifest.write_text(
        json.dumps({
            "status": "partial",
            "expected_event_count": 498,
            "retrieved_event_count": 249,
            "missing_event_count": 249,
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "get_player_paths", lambda tag, year: paths[tag])
    monkeypatch.setattr(
        module,
        "build_ranking",
        lambda **kwargs: [{
            "event_id": "1",
            "tournament": "Test",
            "event": "Singles",
            "excluded": False,
            "total_score": 100,
            "placement_score": 80,
            "uf_points": 20,
            "anomalies": [],
        }],
    )

    with pytest.raises(ValueError):
        module.build_power_ranking(["SUNSET", "Glutonny"], 2026)

    result = module.build_power_ranking(
        ["SUNSET", "Glutonny"],
        2026,
        allow_partial_archives=True,
    )

    assert result["partial"] is True
    assert result["archive_warnings"][0]["tag"] == "SUNSET"
    assert result["players"][1]["archive_status"] == "partial"
