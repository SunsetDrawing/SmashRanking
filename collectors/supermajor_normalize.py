"""Validate and adapt the versioned Supermajor pilot export for ranking input.

The original per-player export is retained unchanged. This adapter emits the
legacy list-of-events shape consumed by ranking/build_ranking.py.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def normalize_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("Supermajor export must be a JSON object.")
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported Supermajor export schema_version.")
    if payload.get("source") != "supermajor":
        raise ValueError("Unexpected Supermajor export source.")

    startgg_player_id = str(payload.get("startgg_player_id", "")).strip()
    supermajor_player_id = str(payload.get("supermajor_player_id", "")).strip()
    events = payload.get("events")

    if not startgg_player_id or not supermajor_player_id:
        raise ValueError("Supermajor export is missing player identity.")
    if not isinstance(events, list):
        raise ValueError("Supermajor export 'events' must be a list.")

    normalized: list[dict[str, Any]] = []
    seen_event_ids: set[str] = set()

    for index, item in enumerate(events):
        if not isinstance(item, dict):
            raise ValueError(f"Event at index {index} must be an object.")

        event_id = str(item.get("startgg_event_id", "")).strip()
        supermajor_event_id = str(item.get("supermajor_event_id", "")).strip()
        event = item.get("event")
        player = item.get("player")
        matches = item.get("matches")
        match_count = item.get("match_count")

        if not event_id or not supermajor_event_id:
            raise ValueError(f"Event at index {index} is missing event identity.")
        if event_id in seen_event_ids:
            raise ValueError(f"Duplicate Start.gg event ID: {event_id}")
        seen_event_ids.add(event_id)

        if not isinstance(event, dict) or not isinstance(player, dict):
            raise ValueError(f"Event {event_id} is missing event/player details.")
        if not isinstance(matches, list):
            raise ValueError(f"Event {event_id} has no valid matches list.")
        if match_count is not None and int(match_count) != len(matches):
            raise ValueError(
                f"Event {event_id} match_count mismatch: "
                f"{match_count} declared, {len(matches)} received."
            )

        returned_player_id = str(player.get("player_id", ""))
        returned_event_id = str(event.get("event_id", ""))
        if returned_player_id != supermajor_player_id:
            raise ValueError(
                f"Event {event_id} belongs to unexpected Supermajor player "
                f"{returned_player_id!r}."
            )
        if returned_event_id != supermajor_event_id:
            raise ValueError(
                f"Event {event_id} returned unexpected Supermajor event "
                f"{returned_event_id!r}."
            )

        # Keep the original nested event/player/match records intact. In
        # particular, character IDs and upset_factor remain available.
        normalized.append({
            "startgg_event_id": event_id,
            "supermajor_event_id": supermajor_event_id,
            "tournament_startgg": item.get("tournament_startgg"),
            "event_startgg": item.get("event_startgg"),
            "event": event,
            "player": player,
            "matches": matches,
            "match_count": len(matches),
        })

    return normalized


def normalize_file(input_path: str | Path, output_path: str | Path) -> list[dict[str, Any]]:
    source = Path(input_path)
    destination = Path(output_path)
    if not source.is_file():
        raise FileNotFoundError(f"Supermajor source export not found: {source}")

    payload = json.loads(source.read_text(encoding="utf-8"))
    normalized = normalize_payload(payload)

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    temporary.replace(destination)
    return normalized


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Versioned per-player Supermajor JSON.")
    parser.add_argument("--output", required=True, help="Normalized ranking-input JSON.")
    args = parser.parse_args()

    events = normalize_file(args.input, args.output)
    print(json.dumps({
        "events_normalized": len(events),
        "matches_normalized": sum(item["match_count"] for item in events),
        "output": args.output,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
