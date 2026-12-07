"""Verify the proposed Supermajor player ID convention against live event data.

A candidate is verified only when Supermajor returns the exact requested player ID
for an event in which the Start.gg index records that player. This tool never edits
the curated identity registry or ranking data.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from collectors.supermajor import (
    EVENT_DELAY,
    build_headers,
    fetch_event,
    load_event_mapping,
    validate_environment,
)

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_DIR / "data" / "index" / "smashranking_players.sqlite3"
LINKS_FILE = PROJECT_DIR / "config" / "supermajor_players.json"
OUTPUT_DIR = PROJECT_DIR / "data" / "supermajor" / "id-pattern-audit"


def candidate_supermajor_id(startgg_player_id: str | int) -> str:
    """Return the syntactic candidate; this is not proof of identity."""
    value = str(startgg_player_id).strip()
    if not value.isdigit():
        raise ValueError(f"Invalid Start.gg player ID: {startgg_player_id!r}")
    return f"S{value}"


def load_existing_links(path: str | Path = LINKS_FILE) -> dict[str, dict[str, str]]:
    source = Path(path)
    if not source.is_file():
        return {}
    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("players"), list):
        raise ValueError("Unsupported Supermajor link registry schema.")
    return {
        str(item["startgg_player_id"]): {
            "supermajor_player_id": str(item["supermajor_player_id"]),
            "status": str(item.get("status", "")),
        }
        for item in payload["players"]
        if isinstance(item, dict) and item.get("startgg_player_id") and item.get("supermajor_player_id")
    }


def build_verification_targets(
    db: sqlite3.Connection,
    event_mapping: dict[str, str],
) -> list[dict[str, Any]]:
    """Return all indexed players and one known mapped event when available."""
    players = db.execute("""
        SELECT player_id, current_tag, current_prefix
        FROM players
        ORDER BY player_id
    """).fetchall()
    mapped_event_ids = set(event_mapping)
    appearances: dict[str, list[dict[str, str]]] = defaultdict(list)

    if mapped_event_ids:
        placeholders = ",".join("?" for _ in mapped_event_ids)
        rows = db.execute(f"""
            SELECT DISTINCT a.player_id, e.event_id, e.name AS event_name,
                   t.name AS tournament_name
            FROM player_appearances a
            JOIN events e ON e.event_id = a.event_id
            JOIN tournaments t ON t.tournament_id = e.tournament_id
            WHERE e.event_id IN ({placeholders})
            ORDER BY a.player_id, e.event_id
        """, sorted(mapped_event_ids)).fetchall()
        for row in rows:
            appearances[str(row["player_id"])].append({
                "eventId": str(row["event_id"]),
                "event": row["event_name"],
                "tournament": row["tournament_name"],
                "supermajor_event_id": event_mapping[str(row["event_id"])],
            })

    targets = []
    for player in players:
        player_id = str(player["player_id"])
        events = appearances.get(player_id, [])
        targets.append({
            "startgg_player_id": player_id,
            "tag": player["current_tag"],
            "prefix": player["current_prefix"],
            "candidate_supermajor_player_id": candidate_supermajor_id(player_id),
            "event": events[0] if events else None,
            "mapped_events_available": len(events),
        })
    return targets


def verify_one(
    session: requests.Session,
    target: dict[str, Any],
    fetcher=fetch_event,
) -> dict[str, Any]:
    event = target["event"]
    result = {
        "startgg_player_id": target["startgg_player_id"],
        "tag": target.get("tag"),
        "prefix": target.get("prefix"),
        "candidate_supermajor_player_id": target["candidate_supermajor_player_id"],
        "mapped_events_available": target["mapped_events_available"],
        "verification_event_id": event["eventId"] if event else None,
        "verification_event": event["event"] if event else None,
        "verification_tournament": event["tournament"] if event else None,
        "status": "untestable_no_mapped_event",
        "details": "",
    }
    if event is None:
        result["details"] = "No indexed appearance has a known Supermajor event mapping."
        return result

    try:
        fetcher(
            session=session,
            event_info=event,
            player_id=result["candidate_supermajor_player_id"],
            supermajor_event_id=event["supermajor_event_id"],
        )
    except Exception as exc:
        message = str(exc)
        result["status"] = (
            "rejected_identity_mismatch"
            if message.startswith("Joueur inattendu :")
            else "inconclusive_api_or_event_error"
        )
        result["details"] = message
        return result

    result["status"] = "verified"
    result["details"] = "Supermajor returned the exact candidate player ID for a known event."
    return result


def write_reports(rows: list[dict[str, Any]], output_dir: str | Path) -> tuple[Path, Path]:
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    json_path = destination / "supermajor_player_id_pattern_audit.json"
    csv_path = destination / "supermajor_player_id_pattern_audit.csv"
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rule_tested": "S + Start.gg player ID",
        "safety": "No identity registry or ranking data was modified.",
        "summary": {
            status: sum(1 for row in rows if row["status"] == status)
            for status in sorted({row["status"] for row in rows})
        },
        "players_examined": len(rows),
        "players": rows,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Some rows include comparison fields for players already present in the
    # curated registry. Build the CSV schema from every row so those optional
    # fields do not make the entire report fail at write time.
    fields = list(dict.fromkeys(
        field for row in rows for field in row
    )) if rows else [
        "startgg_player_id", "tag", "prefix", "candidate_supermajor_player_id",
        "mapped_events_available", "verification_event_id", "verification_event",
        "verification_tournament", "status", "details",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return json_path, csv_path


def run(
    database: str | Path = DEFAULT_DB,
    links_file: str | Path = LINKS_FILE,
    output_dir: str | Path = OUTPUT_DIR,
    max_players: int | None = None,
    delay: float = EVENT_DELAY,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    db_path = Path(database)
    if not db_path.is_file():
        raise FileNotFoundError(f"Start.gg player index database not found: {db_path}")
    event_mapping = load_event_mapping()
    existing_links = load_existing_links(links_file)
    db = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        targets = build_verification_targets(db, event_mapping)
    finally:
        db.close()

    # Only players with at least one known Supermajor event can be tested.
    # Filtering before applying the cap avoids spending time iterating over
    # thousands of players who cannot produce a meaningful API request.
    targets = [target for target in targets if target["event"] is not None]
    if max_players is not None:
        if max_players < 1:
            raise ValueError("max_players must be at least 1.")
        targets = targets[:max_players]

    rows: list[dict[str, Any]] = []
    session = requests.Session()
    if not dry_run:
        validate_environment()
        session.headers.update(build_headers())

    try:
        for index, target in enumerate(targets, start=1):
            if dry_run:
                row = {
                    "startgg_player_id": target["startgg_player_id"],
                    "tag": target["tag"],
                    "prefix": target["prefix"],
                    "candidate_supermajor_player_id": target["candidate_supermajor_player_id"],
                    "mapped_events_available": target["mapped_events_available"],
                    "verification_event_id": target["event"]["eventId"] if target["event"] else None,
                    "verification_event": target["event"]["event"] if target["event"] else None,
                    "verification_tournament": target["event"]["tournament"] if target["event"] else None,
                    "status": "ready_to_verify" if target["event"] else "untestable_no_mapped_event",
                    "details": "Dry run; no Supermajor request sent.",
                }
            else:
                row = verify_one(session, target)
            existing = existing_links.get(row["startgg_player_id"])
            if existing and existing["status"] == "verified":
                row["existing_verified_supermajor_id"] = existing["supermajor_player_id"]
                row["existing_link_matches_candidate"] = (
                    existing["supermajor_player_id"] == row["candidate_supermajor_player_id"]
                )
            rows.append(row)
            print(f"[{index}/{len(targets)}] {row['tag'] or row['startgg_player_id']}: {row['status']}")
            if not dry_run and index < len(targets) and delay > 0:
                time.sleep(delay)
    finally:
        session.close()

    write_reports(rows, output_dir)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--links", default=str(LINKS_FILE))
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--max-players", type=int, default=None,
                        help="Optional cap; omit to examine every indexed player.")
    parser.add_argument("--delay", type=float, default=EVENT_DELAY)
    parser.add_argument("--dry-run", action="store_true",
                        help="Build the audit plan without making Supermajor requests.")
    args = parser.parse_args()
    rows = run(args.db, args.links, args.output_dir, args.max_players, args.delay, args.dry_run)
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[row["status"]] += 1
    print(json.dumps({"players_examined": len(rows), "summary": dict(counts)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
