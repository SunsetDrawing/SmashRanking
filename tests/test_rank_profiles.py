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
