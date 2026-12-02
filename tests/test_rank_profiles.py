import json

import pytest

from ranking.rank_profiles import load_rank_profiles, resolve_rank_multiplier


def test_legacy_profile_preserves_c_and_d_multipliers():
    config = load_rank_profiles()
    profile = config["profiles"]["legacy"]

    assert resolve_rank_multiplier("D", profile) == (1.25, "CONFIGURED")
    assert resolve_rank_multiplier("C", profile) == (1.5, "CONFIGURED")


@pytest.mark.parametrize("rank", ["B", "B+", "A", "A+", "S", "S+"])
def test_recognized_higher_ranks_are_flagged_until_configured(rank):
    config = load_rank_profiles()
    profile = config["profiles"]["legacy"]

    assert resolve_rank_multiplier(rank, profile) == (1.0, "UNCONFIGURED")


def test_unknown_rank_is_distinguished_from_unconfigured_rank():
    config = load_rank_profiles()
    profile = config["profiles"]["legacy"]

    assert resolve_rank_multiplier("X", profile) == (1.0, "UNKNOWN")


def test_missing_rank_is_unranked_not_unknown():
    config = load_rank_profiles()
    profile = config["profiles"]["legacy"]

    assert resolve_rank_multiplier(None, profile) == (1.0, "UNRANKED")


def test_profile_rejects_multiplier_for_unrecognized_rank(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({
        "default_profile": "test",
        "profiles": {
            "test": {
                "recognized_ranks": ["C"],
                "multipliers": {"A": 2.0},
            }
        },
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="unrecognized rank"):
        load_rank_profiles(path)


def test_build_ranking_flags_recognized_but_unconfigured_rank(tmp_path):
    from ranking.build_ranking import build_ranking

    startgg = tmp_path / "startgg.json"
    supermajor = tmp_path / "supermajor.json"
    startgg.write_text(json.dumps([{
        "eventId": "200",
        "event": "Singles",
        "tournament": "Major",
        "numEntrants": 16,
        "placement": 5,
        "isOnline": False,
    }]), encoding="utf-8")
    supermajor.write_text(json.dumps([{
        "startgg_event_id": "200",
        "event": {"online": False, "defacto_tier": {"tier": "B"}},
        "player": {"placement": 5},
        "matches": [],
    }]), encoding="utf-8")

    result = build_ranking(
        startgg_file=startgg,
        supermajor_file=supermajor,
        export=False,
    )[0]

    assert result["rank_status"] == "UNCONFIGURED"
    assert result["rank_multiplier"] == 1.0
    assert "RANK_MULTIPLIER_UNCONFIGURED" in result["anomalies"]


@pytest.mark.parametrize(
    ("rank", "expected_multiplier"),
    [
        ("D", 1.25),
        ("C", 1.5),
        ("B", 1.65),
        ("B+", 1.8),
        ("A", 2.0),
        ("A+", 2.2),
        ("S", 2.4),
        ("S+", 2.6),
    ],
)
def test_progressive_v1_profile_multipliers(rank, expected_multiplier):
    config = load_rank_profiles()
    profile = config["profiles"]["progressive_v1"]

    assert resolve_rank_multiplier(rank, profile) == (
        expected_multiplier,
        "CONFIGURED",
    )
