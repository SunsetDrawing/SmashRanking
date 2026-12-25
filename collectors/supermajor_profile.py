"""Build compact per-player Supermajor summaries from preserved match archives."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CHARACTER_MAP = PROJECT_DIR / "config" / "supermajor_characters.json"


def load_character_names(path: str | Path = DEFAULT_CHARACTER_MAP) -> dict[str, str]:
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("characters"), dict):
        raise ValueError("Unsupported Supermajor character-map schema.")
    result = {}
    for character_id, name in payload["characters"].items():
        key = str(character_id).strip()
        value = str(name).strip()
        if not key or not value:
            raise ValueError("Supermajor character map contains an empty ID or name.")
        result[key] = value
    return result


def _character_ids(values: Any) -> set[str]:
    if not isinstance(values, list):
        return set()
    return {str(value).strip() for value in values if str(value).strip()}


def _integer(value: Any) -> int:
    try:
        return int(value) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def summarize_player_events(
    events: list[dict[str, Any]],
    expected_player_id: str | None = None,
    character_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Summarize collected events and set-level character appearances.

    Character counts represent sets in which a character was listed for the
    player, not individual games. Supermajor's payload does not provide a
    reliable per-game character pick count in this archive format.
    """
    if not isinstance(events, list):
        raise ValueError("Supermajor player archive must be a JSON list.")

    names = character_names or {}
    event_character_counts: Counter[str] = Counter()
    set_character_counts: Counter[str] = Counter()
    match_wins = 0
    match_losses = 0
    matches_collected = 0
    seen_events: set[str] = set()

    for index, event_record in enumerate(events):
        if not isinstance(event_record, dict):
            raise ValueError(f"Supermajor event at index {index} must be an object.")
        player = event_record.get("player")
        if not isinstance(player, dict):
            raise ValueError(f"Supermajor event at index {index} has no player object.")

        player_id = str(player.get("player_id", "")).strip()
        if expected_player_id and player_id != str(expected_player_id):
            raise ValueError(
                f"Supermajor event at index {index} belongs to {player_id!r}, "
                f"expected {expected_player_id!r}."
            )

        event_id = str(event_record.get("startgg_event_id") or event_record.get("event_id") or index)
        if event_id in seen_events:
            raise ValueError(f"Duplicate Supermajor event in player archive: {event_id}.")
        seen_events.add(event_id)

        reported_wins = _integer(player.get("match_wins"))
        reported_losses = _integer(player.get("match_losses"))
        event_wins = 0
        event_losses = 0
        event_player_matches = 0

        event_characters = _character_ids(player.get("characters"))
        for field in ("main_character_id", "backup_main_character_id", "secondary_character_id"):
            value = str(player.get(field) or "").strip()
            if value:
                event_characters.add(value)

        matches = event_record.get("matches") or []
        if not isinstance(matches, list):
            raise ValueError(f"Supermajor event {event_id} has an invalid matches list.")

        for match in matches:
            if not isinstance(match, dict):
                continue
            player_info = None
            for field in ("p1_info", "p2_info"):
                candidate = match.get(field)
                if isinstance(candidate, dict) and str(candidate.get("player_id", "")).strip() == player_id:
                    player_info = candidate
                    break

            winner_id = str(match.get("winner_player_id") or "").strip()
            loser_id = str(match.get("loser_player_id") or "").strip()
            is_player_match = (
                winner_id == player_id
                or loser_id == player_id
                or player_info is not None
            )
            if not is_player_match:
                continue

            event_player_matches += 1
            if winner_id == player_id:
                event_wins += 1
            elif loser_id == player_id:
                event_losses += 1
            elif player_info is not None and player_info.get("is_winner") is not None:
                if player_info["is_winner"]:
                    event_wins += 1
                else:
                    event_losses += 1

            if player_info is None:
                continue
            used = _character_ids(player_info.get("characters"))
            if not used:
                for field in ("main_character_id", "backup_main_character_id"):
                    value = str(player_info.get(field) or "").strip()
                    if value:
                        used.add(value)
            for character_id in used:
                set_character_counts[character_id] += 1
                event_characters.add(character_id)

        if event_player_matches:
            matches_collected += event_player_matches
        else:
            # Some Supermajor event payloads contain player totals but no
            # player-specific match rows (for example, incomplete/live events).
            matches_collected += reported_wins + reported_losses

        if event_wins + event_losses:
            match_wins += event_wins
            match_losses += event_losses
        else:
            match_wins += reported_wins
            match_losses += reported_losses

        for character_id in event_characters:
            event_character_counts[character_id] += 1

    character_ids = set(event_character_counts) | set(set_character_counts)
    characters = [
        {
            "id": character_id,
            "name": names.get(character_id, character_id),
            "event_count": event_character_counts[character_id],
            "set_count": set_character_counts[character_id],
        }
        for character_id in character_ids
    ]
    characters.sort(
        key=lambda item: (-item["set_count"], -item["event_count"], item["name"].casefold())
    )

    return {
        "source": "supermajor",
        "events_collected": len(seen_events),
        "matches_collected": matches_collected,
        "match_wins": match_wins,
        "match_losses": match_losses,
        "characters": characters,
    }


def load_player_summary(
    player_tag: str,
    startgg_player_id: str,
    year: int,
    supermajor_player_id: str | None = None,
    archives_dir: str | Path = "data/players",
    character_map_file: str | Path = DEFAULT_CHARACTER_MAP,
) -> dict[str, Any] | None:
    folder = quote(str(player_tag).strip(), safe="-_")
    source = Path(archives_dir) / folder / "raw" / f"supermajor_{year}.json"
    if not source.is_file():
        return None

    events = json.loads(source.read_text(encoding="utf-8"))
    expected_player_id = supermajor_player_id or f"S{startgg_player_id}"
    # Archive directories are keyed by display tag for backwards compatibility.
    # Tags are not globally unique, so a different indexed player may resolve to
    # the same directory. Never attach another player's Supermajor data.
    archive_player_ids = {
        str(event.get("player", {}).get("player_id", "")).strip()
        for event in events
        if isinstance(event, dict) and isinstance(event.get("player"), dict)
    }
    archive_player_ids.discard("")
    if archive_player_ids and archive_player_ids != {str(expected_player_id)}:
        return None

    summary = summarize_player_events(
        events,
        expected_player_id=expected_player_id,
        character_names=load_character_names(character_map_file),
    )
    return summary
