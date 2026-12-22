"""Collect Supermajor match records for Start.gg-indexed players.

Supermajor IDs are derived from Start.gg Player.id by default. Curator-verified
registry entries may override the convention for exceptional identities. Raw
Supermajor match payloads are preserved so character/game-level fields are not
discarded by early parsing. This collector does not calculate or modify scores.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
import time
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
from config.players import resolve_supermajor_player_id

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_DIR / "data" / "index" / "smashranking_players.sqlite3"
LINKS_FILE = PROJECT_DIR / "config" / "supermajor_players.json"
OUTPUT_DIR = PROJECT_DIR / "data" / "supermajor"
PLAYER_EVENTS_FILE = PROJECT_DIR / "config" / "supermajor_player_events.json"


class SupermajorLinkError(ValueError):
    """Raised when the curated identity registry is invalid."""


def load_verified_links(path: str | Path = LINKS_FILE) -> dict[str, str]:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Supermajor link registry not found: {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("players"), list):
        raise SupermajorLinkError("Unsupported Supermajor link registry schema.")

    verified: dict[str, str] = {}
    seen_supermajor: set[str] = set()
    for item in payload["players"]:
        if not isinstance(item, dict):
            raise SupermajorLinkError("Each Supermajor link must be an object.")
        startgg_id = str(item.get("startgg_player_id", "")).strip()
        supermajor_id = str(item.get("supermajor_player_id", "")).strip()
        status = item.get("status")
        if not startgg_id or not supermajor_id:
            raise SupermajorLinkError("A Supermajor link is missing an identity.")
        if status not in {"verified", "candidate", "rejected"}:
            raise SupermajorLinkError(f"Invalid link status for Start.gg player {startgg_id}.")
        if status != "verified":
            continue
        if startgg_id in verified:
            raise SupermajorLinkError(f"Duplicate verified Start.gg player ID: {startgg_id}")
        if supermajor_id in seen_supermajor:
            raise SupermajorLinkError(f"Supermajor player ID is assigned more than once: {supermajor_id}")
        verified[startgg_id] = supermajor_id
        seen_supermajor.add(supermajor_id)
    return verified


def load_curated_player_events(
    startgg_player_id: str,
    event_mapping: dict[str, str],
    path: str | Path = PLAYER_EVENTS_FILE,
) -> list[dict[str, Any]]:
    """Load explicitly verified player/event appearances missing from the local index."""
    source = Path(path)
    if not source.is_file():
        return []
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported curated Supermajor player-event registry schema.")
    players = payload.get("players")
    if not isinstance(players, dict):
        raise ValueError("Curated Supermajor player-event registry must contain a players object.")
    records = players.get(str(startgg_player_id), [])
    if not isinstance(records, list):
        raise ValueError(f"Curated events for player {startgg_player_id} must be a list.")
    result = []
    seen = set()
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Each curated player event must be an object.")
        event_id = str(item.get("startgg_event_id", "")).strip()
        if not event_id or event_id not in event_mapping:
            raise ValueError(f"Curated event {event_id!r} has no verified Supermajor event mapping.")
        if event_id in seen:
            raise ValueError(f"Duplicate curated event {event_id} for player {startgg_player_id}.")
        seen.add(event_id)
        year = item.get("year")
        if year is not None:
            try:
                year = int(year)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Curated event {event_id} has an invalid year."
                ) from exc
            if year < 2000 or year > 2100:
                raise ValueError(f"Curated event {event_id} has an invalid year.")
        result.append({
            "eventId": event_id,
            "event": str(item.get("event", "Unknown event")),
            "tournament": str(item.get("tournament", "Unknown tournament")),
            "supermajor_event_id": event_mapping[event_id],
            "year": year,
        })
    return result


def load_archived_player_events(
    archive_path: str | Path,
    event_mapping: dict[str, str],
    year: int | None = None,
) -> list[dict[str, Any]]:
    """Load this player's freshly collected Start.gg events with known Supermajor mappings."""
    source = Path(archive_path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Player Start.gg event archive must contain a list.")
    result = []
    seen = set()
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Each archived Start.gg event must be an object.")
        event_id = str(item.get("eventId", "")).strip()
        if not event_id or event_id in seen:
            continue
        seen.add(event_id)
        # Supermajor currently mirrors Start.gg event IDs with an "S" prefix.
        # Prefer an explicit curated mapping, but allow archive-derived candidates
        # so newly collected events are tested against the live API. fetch_event()
        # validates both returned IDs before any payload is accepted.
        supermajor_event_id = event_mapping.get(event_id, f"S{event_id}")
        result.append({
            "eventId": event_id,
            "event": str(item.get("event", "Unknown event")),
            "tournament": str(item.get("tournament", "Unknown tournament")),
            "supermajor_event_id": supermajor_event_id,
            "year": year,
        })
    return result


def find_player_events(
    db: sqlite3.Connection,
    startgg_player_id: str,
    event_mapping: dict[str, str],
    curated_events: list[dict[str, Any]] | None = None,
    year: int | None = None,
) -> list[dict[str, Any]]:
    rows = db.execute("""
        SELECT DISTINCT e.event_id, e.name AS event_name,
               t.name AS tournament_name, t.start_at AS tournament_start_at
        FROM player_appearances a
        JOIN events e ON e.event_id = a.event_id
        JOIN tournaments t ON t.tournament_id = e.tournament_id
        WHERE a.player_id = ?
        ORDER BY t.start_at, e.event_id
    """, (str(startgg_player_id),)).fetchall()

    merged = {
        str(row["event_id"]): {
            "eventId": str(row["event_id"]),
            "event": row["event_name"],
            "tournament": row["tournament_name"],
            "supermajor_event_id": event_mapping[str(row["event_id"])],
        }
        for row in rows
        if str(row["event_id"]) in event_mapping
        and (
            year is None
            or (
                row["tournament_start_at"] is not None
                and datetime.fromtimestamp(
                    int(row["tournament_start_at"]), timezone.utc
                ).year == year
            )
        )
    }
    for item in curated_events or []:
        if year is not None:
            date_row = db.execute(
                """
                SELECT t.start_at
                FROM events e
                JOIN tournaments t ON t.tournament_id = e.tournament_id
                WHERE e.event_id = ?
                """,
                (item["eventId"],),
            ).fetchone()
            if date_row is not None and date_row["start_at"] is not None:
                event_year = datetime.fromtimestamp(
                    int(date_row["start_at"]), timezone.utc
                ).year
            else:
                # A curated appearance may refer to an event outside the
                # geographic/player-index pilot. In that case its year must be
                # explicitly recorded in the verified registry; never infer it.
                event_year = item.get("year")
            if event_year is None or int(event_year) != year:
                continue
        merged.setdefault(item["eventId"], item)
    return sorted(merged.values(), key=lambda item: item["eventId"])


def collect_linked_player(
    session: requests.Session,
    startgg_player_id: str,
    supermajor_player_id: str,
    events: list[dict[str, str]],
    output_dir: str | Path = OUTPUT_DIR,
    fetcher=fetch_event,
    delay: float = EVENT_DELAY,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    output_file = destination / f"{startgg_player_id}.json"
    error_file = destination / f"{startgg_player_id}.errors.json"

    def save() -> None:
        temporary = output_file.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps({
                "schema_version": 1,
                "source": "supermajor",
                "startgg_player_id": str(startgg_player_id),
                "supermajor_player_id": supermajor_player_id,
                "events": results,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output_file)
        error_file.write_text(
            json.dumps(errors, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    for index, event_info in enumerate(events, start=1):
        try:
            # Retry only transient transport failures and upstream 5xx responses.
            # Invalid requests and other permanent errors are recorded immediately.
            max_attempts = 3
            for attempt in range(1, max_attempts + 1):
                try:
                    # fetch_event validates the returned player and event IDs.
                    result = fetcher(
                        session=session,
                        event_info=event_info,
                        player_id=supermajor_player_id,
                        supermajor_event_id=event_info["supermajor_event_id"],
                    )
                    break
                except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                    if attempt >= max_attempts:
                        raise
                    time.sleep(1.0 * (2 ** (attempt - 1)))
                except requests.exceptions.HTTPError as exc:
                    status = exc.response.status_code if exc.response is not None else None
                    if status not in {500, 502, 503, 504} or attempt >= max_attempts:
                        raise
                    time.sleep(1.0 * (2 ** (attempt - 1)))
            results.append(result)
        except Exception as exc:  # preserve per-event progress and continue
            errors.append({
                "eventId": event_info["eventId"],
                "tournament": event_info["tournament"],
                "event": event_info["event"],
                "error": str(exc),
            })
        save()
        if index < len(events) and delay > 0:
            time.sleep(delay)

    return {
        "startgg_player_id": str(startgg_player_id),
        "supermajor_player_id": supermajor_player_id,
        "events_examined": len(events),
        "events_collected": len(results),
        "matches_collected": sum(item["match_count"] for item in results),
        "errors": len(errors),
        "output": str(output_file),
        "error_output": str(error_file),
    }


def run(
    database: str | Path = DEFAULT_DB,
    links_file: str | Path = LINKS_FILE,
    output_dir: str | Path = OUTPUT_DIR,
    player_id: str | None = None,
    year: int | None = None,
    dry_run: bool = False,
    player_archive: str | Path | None = None,
) -> list[dict[str, Any]]:
    db_path = Path(database)
    if not db_path.is_file():
        raise FileNotFoundError(f"Start.gg player index database not found: {db_path}")

    links = load_verified_links(links_file)
    event_mapping = load_event_mapping()
    db = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        if player_id is None:
            mapped_event_ids = sorted(event_mapping)
            indexed_ids = set()
            if mapped_event_ids:
                placeholders = ",".join("?" for _ in mapped_event_ids)
                indexed_ids = {
                    str(row["player_id"])
                    for row in db.execute(
                        f"""
                        SELECT DISTINCT a.player_id
                        FROM player_appearances a
                        JOIN events e ON e.event_id = a.event_id
                        WHERE e.event_id IN ({placeholders})
                        """,
                        mapped_event_ids,
                    ).fetchall()
                }
            # Keep curated identities in the plan even if their appearance is
            # supplied separately in the curated player-event registry.
            indexed_ids.update(links)
        else:
            exists = db.execute(
                "SELECT 1 FROM players WHERE player_id = ?",
                (str(player_id),),
            ).fetchone()
            if exists is None:
                raise ValueError(
                    f"Start.gg player {player_id} is not present in the player index."
                )
            indexed_ids = {str(player_id)}

        # Every eligible indexed Start.gg player gets the conventional S{Player.id}
        # identity. Curator-verified registry entries remain explicit overrides.
        selected = {
            key: links.get(key, resolve_supermajor_player_id(key))
            for key in sorted(indexed_ids)
        }
        if len(set(selected.values())) != len(selected):
            raise SupermajorLinkError(
                "Two Start.gg players resolve to the same Supermajor player ID."
            )

        plan = {}
        for key in selected:
            curated = load_curated_player_events(key, event_mapping)
            if player_archive is not None and (player_id is None or key == str(player_id)):
                curated.extend(load_archived_player_events(player_archive, event_mapping, year))
            plan[key] = find_player_events(db, key, event_mapping, curated, year)
    finally:
        db.close()

    if dry_run:
        return [{
            "startgg_player_id": key,
            "supermajor_player_id": value,
            "mapped_events": len(plan[key]),
        } for key, value in selected.items()]

    validate_environment()
    summaries = []
    with requests.Session() as session:
        session.headers.update(build_headers())
        for startgg_id, supermajor_id in selected.items():
            # Players without a mapped Supermajor event have nothing to collect.
            # Their derived identity is still exposed by the public player index.
            if not plan[startgg_id]:
                continue
            summaries.append(collect_linked_player(
                session, startgg_id, supermajor_id, plan[startgg_id], output_dir
            ))
    return summaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--links", default=str(LINKS_FILE))
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--player-id", help="Limit to one Start.gg player ID.")
    parser.add_argument("--year", type=int, help="Limit events to the UTC tournament year.")
    parser.add_argument("--dry-run", action="store_true", help="List verified links and mapped events without API requests.")
    parser.add_argument("--player-archive", help="Include mapped events from this player’s freshly collected Start.gg archive.")
    args = parser.parse_args()
    summaries = run(
        database=args.db,
        links_file=args.links,
        output_dir=args.output_dir,
        player_id=args.player_id,
        year=args.year,
        dry_run=args.dry_run,
        player_archive=args.player_archive,
    )
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
