"""Export a compact, public player-search index from the collector SQLite database."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from config.players import resolve_supermajor_player_id
from config.settings import RANKING_YEAR
from collectors.supermajor_profile import load_player_summary


def load_verified_supermajor_links(path: str | Path) -> dict[str, str]:
    source = Path(path)
    if not source.is_file():
        return {}
    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("players"), list):
        raise ValueError("Unsupported Supermajor player-link registry schema.")
    links: dict[str, str] = {}
    used_ids: set[str] = set()
    for profile in payload["players"]:
        if profile.get("status") != "verified":
            continue
        startgg_id = str(profile.get("startgg_player_id", "")).strip()
        supermajor_id = str(profile.get("supermajor_player_id", "")).strip()
        if not startgg_id or not supermajor_id:
            raise ValueError("Verified Supermajor links require both player IDs.")
        if startgg_id in links:
            raise ValueError(f"Duplicate verified Start.gg player ID: {startgg_id}")
        if supermajor_id in used_ids:
            raise ValueError(f"Supermajor player ID is assigned more than once: {supermajor_id}")
        links[startgg_id] = supermajor_id
        used_ids.add(supermajor_id)
    return links


def export_index(
    database: str | Path,
    output: str | Path,
    profiles_file: str | Path = "config/players.json",
    supermajor_links_file: str | Path = "config/supermajor_players.json",
    archives_dir: str | Path = "data/players",
    year: int = RANKING_YEAR,
) -> int:
    db_path = Path(database)
    if not db_path.is_file():
        raise FileNotFoundError(f"Player index database not found: {db_path}")
    connection = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute("""
            SELECT p.player_id, p.current_tag, p.current_prefix,
                   p.startgg_user_id, p.startgg_user_slug,
                   COUNT(DISTINCT a.event_id) AS event_count,
                   MIN(t.start_at) AS first_event_at,
                   MAX(t.start_at) AS last_event_at
            FROM players p
            LEFT JOIN player_appearances a ON a.player_id = p.player_id
            LEFT JOIN events e ON e.event_id = a.event_id
            LEFT JOIN tournaments t ON t.tournament_id = e.tournament_id
            WHERE p.current_tag IS NOT NULL AND TRIM(p.current_tag) <> ''
            GROUP BY p.player_id
            ORDER BY p.current_tag COLLATE NOCASE, p.player_id
        """).fetchall()
        players = []
        for row in rows:
            slug = row["startgg_user_slug"]
            players.append({
                "tag": row["current_tag"],
                "prefix": row["current_prefix"],
                "startgg_player_id": row["player_id"],
                "startgg_user_id": row["startgg_user_id"],
                "startgg_user_slug": slug,
                "startgg_profile_url": f"https://www.start.gg/{slug}" if slug else None,
                "event_count": row["event_count"],
                "first_event_at": row["first_event_at"],
                "last_event_at": row["last_event_at"],
            })
    finally:
        connection.close()

    # Include explicitly configured roster identities even when they have no
    # appearance in the bounded tournament sample. Their zero event count is
    # intentional and must not be interpreted as a competitive result.
    by_player_id = {str(player["startgg_player_id"]): player for player in players}
    profiles_path = Path(profiles_file)
    profile_supermajor_links: dict[str, str] = {}
    if profiles_path.is_file():
        profile_data = json.loads(profiles_path.read_text(encoding="utf-8"))
        profiles = profile_data.get("players", [])
        for profile in profiles:
            if not profile.get("enabled", True) or not profile.get("startgg_player_id"):
                continue
            player_id = str(profile["startgg_player_id"])
            if profile.get("supermajor_player_id"):
                profile_supermajor_links[player_id] = str(profile["supermajor_player_id"]).strip()
            entry = by_player_id.get(player_id)
            if entry is None:
                slug = profile.get("startgg_profile_url", "").rstrip("/").split("/")[-1]
                entry = {
                    "tag": profile["tag"],
                    "prefix": profile.get("prefix"),
                    "startgg_player_id": player_id,
                    "startgg_user_id": str(profile["startgg_user_id"]) if profile.get("startgg_user_id") else None,
                    "startgg_user_slug": slug or None,
                    "startgg_profile_url": profile.get("startgg_profile_url"),
                    "event_count": 0,
                    "first_event_at": None,
                    "last_event_at": None,
                    "source": "configured_roster",
                }
                players.append(entry)
                by_player_id[player_id] = entry
            else:
                if not entry.get("prefix") and profile.get("prefix"):
                    entry["prefix"] = profile["prefix"]
                entry["source"] = "tournament_index"
            for field in ("country_code", "main_character", "main_character_icon_url"):
                if profile.get(field):
                    entry[field] = profile[field]

    # Publish the conventional Supermajor identity for every indexed player.
    # Curator-verified links override it only for exceptional identity mappings;
    # candidate and rejected records are never exposed.
    for entry in players:
        entry["supermajor_player_id"] = resolve_supermajor_player_id(
            entry["startgg_player_id"]
        )
    for startgg_id, supermajor_id in profile_supermajor_links.items():
        entry = by_player_id.get(startgg_id)
        if entry is not None:
            entry["supermajor_player_id"] = supermajor_id
    for startgg_id, supermajor_id in load_verified_supermajor_links(supermajor_links_file).items():
        entry = by_player_id.get(startgg_id)
        if entry is not None:
            entry["supermajor_player_id"] = supermajor_id

    supermajor_owners: dict[str, str] = {}
    for entry in players:
        supermajor_id = entry["supermajor_player_id"]
        startgg_id = str(entry["startgg_player_id"])
        previous = supermajor_owners.get(supermajor_id)
        if previous is not None and previous != startgg_id:
            raise ValueError(
                f"Supermajor player ID {supermajor_id} is assigned to both "
                f"Start.gg players {previous} and {startgg_id}."
            )
        supermajor_owners[supermajor_id] = startgg_id

    # Attach compact Supermajor statistics only when a durable player archive
    # exists. Raw match data stays in the archive branch.
    for entry in players:
        summary = load_player_summary(
            player_tag=entry["tag"],
            startgg_player_id=str(entry["startgg_player_id"]),
            year=year,
            supermajor_player_id=entry["supermajor_player_id"],
            archives_dir=archives_dir,
        )
        if summary is not None:
            entry["supermajor_stats"] = summary

    players.sort(key=lambda player: (player["tag"].casefold(), str(player["startgg_player_id"])))
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(players),
        "players": players,
    }
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return len(players)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/index/smashranking_players.sqlite3")
    parser.add_argument("--output", default="prototype/data/player-index.json")
    parser.add_argument("--supermajor-links", default="config/supermajor_players.json")
    parser.add_argument("--archives-dir", default="data/players")
    parser.add_argument("--year", type=int, default=RANKING_YEAR)
    args = parser.parse_args()
    count = export_index(
        args.db,
        args.output,
        supermajor_links_file=args.supermajor_links,
        archives_dir=args.archives_dir,
        year=args.year,
    )
    print(f"Exported {count} searchable players to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
