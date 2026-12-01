import json

from ranking.compare_rank_profiles import compare_rank_profiles


def test_comparison_runs_both_profiles_without_overwriting_ranking_exports(tmp_path):
    player_root = tmp_path / "players"
    (player_root / "Test" / "raw").mkdir(parents=True)
    (player_root / "Test" / "exports").mkdir(parents=True)

    # Redirect the path module's data root to an isolated test directory.
    import config.paths as player_paths
    monkeypatch_data = player_paths.DATA_DIR
    player_paths.DATA_DIR = tmp_path

    try:
        paths = player_paths.get_player_paths("Test", 2026)
        paths.event_entrants.write_text(json.dumps([
            {
                "eventId": "100",
                "event": "Singles",
                "tournament": "Test Major",
                "numEntrants": 32,
                "placement": 3,
                "isOnline": False,
            }
        ]), encoding="utf-8")
        paths.supermajor.write_text(json.dumps([
            {
                "startgg_event_id": "100",
                "event": {
                    "online": False,
                    "num_entrants": 30,
                    "defacto_tier": {"tier": "B"},
                },
                "player": {"placement": 3},
                "matches": [{"upset_factor": 2}],
            }
        ]), encoding="utf-8")

        profile_file = tmp_path / "profiles.json"
        profile_file.write_text(json.dumps({
            "default_profile": "legacy",
            "profiles": {
                "legacy": {
                    "recognized_ranks": ["B"],
                    "multipliers": {},
                },
                "progressive": {
                    "recognized_ranks": ["B"],
                    "multipliers": {"B": 1.65},
                },
            },
        }), encoding="utf-8")

        report = compare_rank_profiles(
            "Test",
            year=2026,
            baseline_profile="legacy",
            candidate_profile="progressive",
            profile_file=profile_file,
            output_dir=tmp_path / "out",
        )

        event = report["events"][0]
        assert report["summary"]["baseline_total"] == 47.0
        assert report["summary"]["candidate_total"] == 64.55
        assert report["summary"]["score_delta"] == 17.55
        assert event["uf_points"] == 20
        assert event["participants_startgg"] == 32
        assert event["participants_supermajor"] == 30
        assert event["participants_used"] == 30
        assert event["participants_source"] == "minimum_both"
        assert event["participants_delta"] == 2
        assert "NOMBRE_PARTICIPANTS_DIFFERENT" in event["anomalies"]
        assert (tmp_path / "out" / "rank_profile_comparison_2026.json").is_file()
        csv_text = (tmp_path / "out" / "rank_profile_comparison_2026.csv").read_text(
            encoding="utf-8-sig"
        )
        assert "NOMBRE_PARTICIPANTS_DIFFERENT" in csv_text
    finally:
        player_paths.DATA_DIR = monkeypatch_data
