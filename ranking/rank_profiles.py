"""Load and resolve configurable tournament-rank scoring profiles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config.settings import CONFIG_DIR

RANK_PROFILES_FILE = CONFIG_DIR / "rank_profiles.json"


def load_rank_profiles(path: str | Path | None = None) -> dict[str, Any]:
    source = Path(path) if path is not None else RANK_PROFILES_FILE
    if not source.is_file():
        raise FileNotFoundError(f"Rank profile configuration not found: {source}")

    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("profiles"), dict):
        raise ValueError("Rank profile configuration must contain a profiles object.")

    default_name = payload.get("default_profile")
    if default_name not in payload["profiles"]:
        raise ValueError("Default rank profile is not defined.")

    for name, profile in payload["profiles"].items():
        if not isinstance(profile, dict):
            raise ValueError(f"Rank profile {name!r} must be an object.")
        recognized = profile.get("recognized_ranks")
        multipliers = profile.get("multipliers")
        if not isinstance(recognized, list) or not all(
            isinstance(rank, str) and rank.strip() for rank in recognized
        ):
            raise ValueError(f"Rank profile {name!r} has invalid recognized_ranks.")
        if len({rank.strip().upper() for rank in recognized}) != len(recognized):
            raise ValueError(f"Rank profile {name!r} contains duplicate ranks.")
        if not isinstance(multipliers, dict):
            raise ValueError(f"Rank profile {name!r} has invalid multipliers.")
        recognized_set = {rank.strip().upper() for rank in recognized}
        for rank, multiplier in multipliers.items():
            if rank.strip().upper() not in recognized_set:
                raise ValueError(
                    f"Multiplier configured for unrecognized rank {rank!r} "
                    f"in profile {name!r}."
                )
            if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or multiplier <= 0:
                raise ValueError(f"Invalid multiplier for rank {rank!r}.")
    return payload


def resolve_rank_multiplier(
    rank: str | None,
    profile: dict[str, Any],
) -> tuple[float, str]:
    """Return multiplier and status: CONFIGURED, UNCONFIGURED, UNKNOWN, or UNRANKED."""
    if rank is None or not str(rank).strip():
        return 1.0, "UNRANKED"

    normalized = str(rank).strip().upper()
    recognized = {item.strip().upper() for item in profile["recognized_ranks"]}
    multipliers = {
        key.strip().upper(): value
        for key, value in profile["multipliers"].items()
    }

    if normalized not in recognized:
        return 1.0, "UNKNOWN"
    if normalized not in multipliers:
        return 1.0, "UNCONFIGURED"
    return float(multipliers[normalized]), "CONFIGURED"
