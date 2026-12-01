"""Export a compact, public player-search index from the collector SQLite database."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def export_index(database: str | Path, output: str | Path) -> int:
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
    args = parser.parse_args()
    count = export_index(args.db, args.output)
    print(f"Exported {count} searchable players to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
