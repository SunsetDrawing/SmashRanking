"""Audit participant totals between Start.gg and Supermajor archives."""

import argparse
import csv
import json

from config.paths import get_player_paths
from config.players import get_enabled_players
from config.settings import RANKING_YEAR


def _count(value, source, event_id):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"Invalid {source} participant count for event {event_id}: {value!r}"
        )
    return value


def audit_participant_counts(startgg_events, supermajor_events):
    """Return one auditable row per Start.gg event without changing scoring."""
    if not isinstance(startgg_events, list) or not isinstance(supermajor_events, list):
        raise ValueError("Both event archives must be JSON lists.")

    supermajor_by_id = {}
    for event in supermajor_events:
        event_id = str(event.get("startgg_event_id") or "").strip()
        if not event_id:
            raise ValueError("A Supermajor archive entry is missing startgg_event_id.")
        if event_id in supermajor_by_id:
            raise ValueError(f"Duplicate Supermajor event ID: {event_id}")
        supermajor_by_id[event_id] = event

    seen = set()
    rows = []
    for event in startgg_events:
        event_id = str(event.get("eventId") or "").strip()
        if not event_id:
            raise ValueError("A Start.gg event is missing eventId.")
        if event_id in seen:
            raise ValueError(f"Duplicate Start.gg event ID: {event_id}")
        seen.add(event_id)

        sm = supermajor_by_id.get(event_id)
        sg_count = _count(event.get("numEntrants"), "Start.gg", event_id)
        sm_event = (sm or {}).get("event") or {}
        sm_count = _count(sm_event.get("num_entrants"), "Supermajor", event_id)

        if sm is None:
            status = "SUPERMAJOR_MISSING"
        elif sg_count is None and sm_count is None:
            status = "BOTH_COUNTS_MISSING"
        elif sg_count is None:
            status = "STARTGG_COUNT_MISSING"
        elif sm_count is None:
            status = "SUPERMAJOR_COUNT_MISSING"
        elif sg_count != sm_count:
            status = "COUNT_MISMATCH"
        else:
            status = "MATCH"

        rows.append({
            "event_id": event_id,
            "tournament": event.get("tournament"),
            "event": event.get("event"),
            "participants_startgg": sg_count,
            "participants_supermajor": sm_count,
            "delta_startgg_minus_supermajor": (
                sg_count - sm_count
                if sg_count is not None and sm_count is not None
                else None
            ),
            "status": status,
            "placement_startgg": event.get("placement"),
            "placement_supermajor": (sm or {}).get("player", {}).get("placement"),
            "supermajor_event_status": sm_event.get("event_status"),
            "supermajor_is_complete": sm_event.get("is_complete"),
            "teams_format": sm_event.get("teams_format"),
        })

    return rows


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def audit_player(player, year=RANKING_YEAR):
    paths = get_player_paths(player.tag, year)
    startgg = load_json(paths.event_entrants)
    supermajor = load_json(paths.supermajor)
    rows = audit_participant_counts(startgg, supermajor)

    paths.create_directories()
    json_path = paths.exports / f"participant_audit_{year}.json"
    csv_path = paths.exports / f"participant_audit_{year}.csv"

    summary = {
        "player": player.tag,
        "year": year,
        "startgg_events": len(startgg),
        "supermajor_events": len(supermajor),
        "matched": sum(row["status"] == "MATCH" for row in rows),
        "mismatches": sum(row["status"] == "COUNT_MISMATCH" for row in rows),
        "supermajor_missing": sum(row["status"] == "SUPERMAJOR_MISSING" for row in rows),
        "missing_counts": sum("COUNT_MISSING" in row["status"] or row["status"] == "BOTH_COUNTS_MISSING" for row in rows),
        "events": rows,
    }

    with json_path.open("w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)

    fieldnames = list(rows[0].keys()) if rows else [
        "event_id", "tournament", "event", "participants_startgg",
        "participants_supermajor", "delta_startgg_minus_supermajor", "status",
        "placement_startgg", "placement_supermajor",
        "supermajor_event_status", "supermajor_is_complete", "teams_format",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(
        f"{player.tag}: {summary['matched']} identiques, "
        f"{summary['mismatches']} divergences, "
        f"{summary['supermajor_missing']} sans archive Supermajor."
    )
    print(f"Rapports: {json_path} | {csv_path}")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, default=RANKING_YEAR)
    parser.add_argument("--player", help="Tag d'un joueur; par défaut tous les joueurs actifs.")
    args = parser.parse_args()

    players = get_enabled_players()
    if args.player:
        players = [player for player in players if player.tag.casefold() == args.player.casefold()]
        if not players:
            parser.error(f"Joueur actif introuvable: {args.player}")

    for player in players:
        audit_player(player, args.year)


if __name__ == "__main__":
    main()
