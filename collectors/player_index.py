"""Build a persistent player index from Start.gg Ultimate tournament entrants.

This is an incremental, read-only collector. It never modifies ranking scores.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import requests

API_URL = "https://api.start.gg/gql/alpha"
ULTIMATE_VIDEOGAME_ID = 1386
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100
REQUESTS_PER_MINUTE = 70
REQUEST_INTERVAL = 60.0 / REQUESTS_PER_MINUTE
REQUEST_TIMEOUT = 45

TOURNAMENTS_QUERY = """
query IndexUltimateTournaments($page: Int!, $perPage: Int!, $videogameId: ID!, $countryCode: String) {
  tournaments(query: {
    page: $page
    perPage: $perPage
    sortBy: "endAt desc"
    filter: { past: true, videogameIds: [$videogameId], countryCode: $countryCode }
  }) {
    pageInfo { total totalPages page perPage }
    nodes {
      id
      name
      slug
      countryCode
      startAt
      endAt
      events(filter: { videogameId: [$videogameId] }) {
        id
        name
        numEntrants
        entrantSizeMin
      }
    }
  }
}
"""

EVENT_ENTRANTS_QUERY = """
query IndexEventEntrants($eventId: ID!, $page: Int!, $perPage: Int!) {
  event(id: $eventId) {
    id
    name
    entrants(query: { page: $page, perPage: $perPage }) {
      pageInfo { total totalPages page perPage }
      nodes {
        id
        name
        participants {
          id
          gamerTag
          prefix
          player {
            id
            gamerTag
            prefix
          }
          user {
            id
            slug
          }
        }
      }
    }
  }
}
"""


class StartGGError(RuntimeError):
    """Raised when Start.gg returns an unusable or incomplete response."""


@dataclass(frozen=True)
class CollectionStats:
    tournaments_seen: int
    events_seen: int
    entrant_pages: int
    participants_seen: int
    linked_players_seen: int
    unresolved_participants: int
    distinct_players_total: int
    new_players_this_run: int
    previously_known_appearances: int
    coverage_start: str | None
    coverage_end: str | None
    invalid_tournaments_pruned: int


class StartGGClient:
    def __init__(
        self,
        token: str,
        session: requests.Session | None = None,
        request_interval: float = REQUEST_INTERVAL,
        sleep=time.sleep,
    ):
        if not token:
            raise ValueError("STARTGG_TOKEN is required.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        })
        self.request_interval = max(0.0, request_interval)
        self.sleep = sleep
        self._last_request_at: float | None = None

    def execute(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.request_interval:
                self.sleep(self.request_interval - elapsed)

        for attempt in range(4):
            try:
                response = self.session.post(
                    API_URL,
                    json={"query": query, "variables": variables},
                    timeout=REQUEST_TIMEOUT,
                )
                self._last_request_at = time.monotonic()
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt == 3:
                        response.raise_for_status()
                    retry_after = response.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else min(2 ** attempt, 20)
                    self.sleep(delay)
                    continue
                response.raise_for_status()
                payload = response.json()
            except requests.RequestException as exc:
                if attempt == 3:
                    raise StartGGError("Start.gg request failed.") from exc
                self.sleep(min(2 ** attempt, 20))
                continue
            except ValueError as exc:
                raise StartGGError("Start.gg returned invalid JSON.") from exc

            if payload.get("errors"):
                messages = "; ".join(
                    str(item.get("message", "GraphQL error"))
                    for item in payload["errors"]
                )
                raise StartGGError(f"Start.gg GraphQL error: {messages}")

            data = payload.get("data")
            if not isinstance(data, dict):
                raise StartGGError("Start.gg response is missing data.")
            return data

        raise StartGGError("Start.gg request exhausted retries.")

    def iter_tournaments(
        self,
        videogame_id: int = ULTIMATE_VIDEOGAME_ID,
        per_page: int = DEFAULT_PAGE_SIZE,
        max_tournaments: int | None = None,
        country_code: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        if not 1 <= per_page <= MAX_PAGE_SIZE:
            raise ValueError(f"per_page must be between 1 and {MAX_PAGE_SIZE}.")
        if max_tournaments is not None and max_tournaments < 1:
            raise ValueError("max_tournaments must be at least 1.")
        page = 1
        yielded = 0
        while True:
            data = self.execute(TOURNAMENTS_QUERY, {
                "page": page,
                "perPage": per_page,
                "videogameId": str(videogame_id),
                "countryCode": country_code.upper() if country_code else None,
            })
            connection = data.get("tournaments")
            if not isinstance(connection, dict):
                raise StartGGError("Tournament connection is missing.")
            nodes = connection.get("nodes") or []
            page_info = connection.get("pageInfo") or {}
            total_pages = page_info.get("totalPages")
            if total_pages is None:
                raise StartGGError("Tournament pagination metadata is missing.")
            if not nodes:
                if page < int(total_pages):
                    raise StartGGError(f"Tournament page {page} is unexpectedly empty.")
                break
            for tournament in nodes:
                yield tournament
                yielded += 1
                if max_tournaments is not None and yielded >= max_tournaments:
                    return
            if page >= int(total_pages):
                break
            page += 1

    def iter_event_participants(
        self,
        event_id: int | str,
        per_page: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[tuple[dict[str, Any], dict[str, Any], int]]:
        if not 1 <= per_page <= MAX_PAGE_SIZE:
            raise ValueError(f"per_page must be between 1 and {MAX_PAGE_SIZE}.")
        page = 1
        event_meta: dict[str, Any] | None = None
        while True:
            data = self.execute(EVENT_ENTRANTS_QUERY, {
                "eventId": str(event_id),
                "page": page,
                "perPage": per_page,
            })
            event = data.get("event")
            if not isinstance(event, dict):
                raise StartGGError(f"Event {event_id} was not returned.")
            event_meta = {"id": event.get("id"), "name": event.get("name")}
            connection = event.get("entrants") or {}
            nodes = connection.get("nodes") or []
            page_info = connection.get("pageInfo") or {}
            total_pages = page_info.get("totalPages")
            if total_pages is None:
                raise StartGGError(f"Event {event_id} pagination metadata is missing.")
            if not nodes and page < int(total_pages):
                raise StartGGError(f"Event {event_id} page {page} is unexpectedly empty.")
            for entrant in nodes:
                for participant in entrant.get("participants") or []:
                    yield event_meta, {"entrant": entrant, "participant": participant}, page
            if page >= int(total_pages):
                break
            page += 1


def open_database(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript("""
    CREATE TABLE IF NOT EXISTS tournaments (
      tournament_id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      slug TEXT,
      start_at INTEGER,
      end_at INTEGER,
      country_code TEXT,
      indexed_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS events (
      event_id TEXT PRIMARY KEY,
      tournament_id TEXT NOT NULL REFERENCES tournaments(tournament_id),
      name TEXT NOT NULL,
      num_entrants INTEGER,
      entrant_size_min INTEGER,
      indexed_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS players (
      player_id TEXT PRIMARY KEY,
      current_tag TEXT,
      current_prefix TEXT,
      startgg_user_id TEXT,
      startgg_user_slug TEXT,
      first_seen_at TEXT NOT NULL,
      last_seen_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS player_appearances (
      player_id TEXT NOT NULL REFERENCES players(player_id),
      event_id TEXT NOT NULL REFERENCES events(event_id),
      entrant_id TEXT,
      participant_id TEXT,
      event_tag TEXT,
      event_prefix TEXT,
      indexed_at TEXT NOT NULL,
      PRIMARY KEY (player_id, event_id, participant_id)
    );
    CREATE TABLE IF NOT EXISTS unresolved_participants (
      event_id TEXT NOT NULL REFERENCES events(event_id),
      entrant_id TEXT,
      participant_id TEXT NOT NULL,
      event_tag TEXT,
      event_prefix TEXT,
      indexed_at TEXT NOT NULL,
      PRIMARY KEY (event_id, participant_id)
    );
    CREATE INDEX IF NOT EXISTS idx_players_tag ON players(current_tag COLLATE NOCASE);
    CREATE INDEX IF NOT EXISTS idx_appearances_event ON player_appearances(event_id);
    CREATE INDEX IF NOT EXISTS idx_unresolved_tag ON unresolved_participants(event_tag COLLATE NOCASE);
    """)
    # Backward-compatible migrations for databases created before event metadata.
    tournament_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(tournaments)")
    }
    if "country_code" not in tournament_columns:
        connection.execute("ALTER TABLE tournaments ADD COLUMN country_code TEXT")
    event_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(events)")
    }
    if "num_entrants" not in event_columns:
        connection.execute("ALTER TABLE events ADD COLUMN num_entrants INTEGER")
    if "entrant_size_min" not in event_columns:
        connection.execute("ALTER TABLE events ADD COLUMN entrant_size_min INTEGER")
    return connection


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def upsert_tournament(db: sqlite3.Connection, tournament: dict[str, Any]) -> None:
    tournament_id = tournament.get("id")
    if tournament_id is None:
        raise StartGGError("A tournament is missing its id.")
    now = _utc_now()
    db.execute("""
      INSERT INTO tournaments(tournament_id, name, slug, start_at, end_at, country_code, indexed_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(tournament_id) DO UPDATE SET
        name=excluded.name, slug=excluded.slug,
        start_at=excluded.start_at, end_at=excluded.end_at,
        country_code=COALESCE(excluded.country_code, tournaments.country_code),
        indexed_at=excluded.indexed_at
    """, (
        str(tournament_id), tournament.get("name") or "Unknown tournament",
        tournament.get("slug"), tournament.get("startAt"),
        tournament.get("endAt"), tournament.get("countryCode"), now,
    ))
    for event in tournament.get("events") or []:
        event_id = event.get("id")
        if event_id is None:
            continue
        db.execute("""
          INSERT INTO events(
            event_id, tournament_id, name, num_entrants, entrant_size_min, indexed_at
          ) VALUES (?, ?, ?, ?, ?, ?)
          ON CONFLICT(event_id) DO UPDATE SET
            tournament_id=excluded.tournament_id,
            name=excluded.name,
            num_entrants=COALESCE(excluded.num_entrants, events.num_entrants),
            entrant_size_min=COALESCE(excluded.entrant_size_min, events.entrant_size_min),
            indexed_at=excluded.indexed_at
        """, (
            str(event_id), str(tournament_id),
            event.get("name") or "Unknown event",
            event.get("numEntrants"), event.get("entrantSizeMin"), now,
        ))


def upsert_participant(
    db: sqlite3.Connection,
    event_id: str,
    record: dict[str, Any],
) -> tuple[bool, bool]:
    entrant = record["entrant"]
    participant = record["participant"]
    player = participant.get("player") or {}
    player_id = player.get("id")
    participant_id = participant.get("id")
    if participant_id is None:
        # Without a stable participant id, we cannot safely deduplicate.
        return False, player_id is None

    now = _utc_now()
    tag = participant.get("gamerTag") or player.get("gamerTag")
    prefix = participant.get("prefix") or player.get("prefix")
    entrant_id = entrant.get("id")

    if player_id is None:
        db.execute("""
          INSERT INTO unresolved_participants(
            event_id, entrant_id, participant_id, event_tag, event_prefix, indexed_at
          ) VALUES (?, ?, ?, ?, ?, ?)
          ON CONFLICT(event_id, participant_id) DO UPDATE SET
            entrant_id=excluded.entrant_id, event_tag=excluded.event_tag,
            event_prefix=excluded.event_prefix, indexed_at=excluded.indexed_at
        """, (event_id, str(entrant_id) if entrant_id is not None else None,
              str(participant_id), tag, prefix, now))
        return True, True

    user = participant.get("user") or {}
    player_id = str(player_id)
    user_id = user.get("id")
    user_slug = user.get("slug")
    db.execute("""
      INSERT INTO players(
        player_id, current_tag, current_prefix, startgg_user_id,
        startgg_user_slug, first_seen_at, last_seen_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(player_id) DO UPDATE SET
        current_tag=COALESCE(excluded.current_tag, players.current_tag),
        current_prefix=COALESCE(excluded.current_prefix, players.current_prefix),
        startgg_user_id=COALESCE(excluded.startgg_user_id, players.startgg_user_id),
        startgg_user_slug=COALESCE(excluded.startgg_user_slug, players.startgg_user_slug),
        last_seen_at=excluded.last_seen_at
    """, (player_id, player.get("gamerTag"), player.get("prefix"),
          str(user_id) if user_id is not None else None,
          user_slug, now, now))
    db.execute("""
      INSERT INTO player_appearances(
        player_id, event_id, entrant_id, participant_id,
        event_tag, event_prefix, indexed_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(player_id, event_id, participant_id) DO UPDATE SET
        entrant_id=excluded.entrant_id, event_tag=excluded.event_tag,
        event_prefix=excluded.event_prefix, indexed_at=excluded.indexed_at
    """, (player_id, event_id,
          str(entrant_id) if entrant_id is not None else None,
          str(participant_id), tag, prefix, now))
    return True, False


def prune_non_past_tournaments(db: sqlite3.Connection, now_timestamp: int) -> int:
    """Remove cached tournaments that are future-dated or lack reliable dates.

    Their event appearances and now-orphaned players are removed as well, so
    a previous upcoming-tournament scan cannot contaminate the historical index.
    """
    invalid_rows = db.execute("""
      SELECT tournament_id FROM tournaments
      WHERE start_at IS NULL OR end_at IS NULL
         OR start_at > ? OR end_at > ?
    """, (now_timestamp, now_timestamp)).fetchall()
    tournament_ids = [row[0] for row in invalid_rows]
    if not tournament_ids:
        return 0

    placeholders = ",".join("?" for _ in tournament_ids)
    event_rows = db.execute(
        f"SELECT event_id FROM events WHERE tournament_id IN ({placeholders})",
        tournament_ids,
    ).fetchall()
    event_ids = [row[0] for row in event_rows]
    if event_ids:
        event_placeholders = ",".join("?" for _ in event_ids)
        db.execute(
            f"DELETE FROM player_appearances WHERE event_id IN ({event_placeholders})",
            event_ids,
        )
        db.execute(
            f"DELETE FROM unresolved_participants WHERE event_id IN ({event_placeholders})",
            event_ids,
        )
        db.execute(
            f"DELETE FROM events WHERE event_id IN ({event_placeholders})",
            event_ids,
        )
    db.execute(
        f"DELETE FROM tournaments WHERE tournament_id IN ({placeholders})",
        tournament_ids,
    )
    db.execute("""
      DELETE FROM players
      WHERE NOT EXISTS (
        SELECT 1 FROM player_appearances
        WHERE player_appearances.player_id = players.player_id
      )
    """)
    db.commit()
    return len(tournament_ids)


def collect_index(
    client: StartGGClient,
    db: sqlite3.Connection,
    per_page: int = DEFAULT_PAGE_SIZE,
    max_tournaments: int | None = None,
    country_code: str | None = None,
) -> CollectionStats:
    tournaments_seen = events_seen = entrant_pages = 0
    participants_seen = linked_players_seen = unresolved = 0
    previously_known_appearances = 0
    now_timestamp = int(datetime.now(timezone.utc).timestamp())
    invalid_tournaments_pruned = prune_non_past_tournaments(db, now_timestamp)
    players_before = {
        row[0] for row in db.execute("SELECT player_id FROM players")
    }
    new_players_seen: set[str] = set()

    for tournament in client.iter_tournaments(
        per_page=per_page, max_tournaments=max_tournaments,
        country_code=country_code,
    ):
        start_at = tournament.get("startAt")
        end_at = tournament.get("endAt")
        # Require both dates and reject anything not fully finished. The API's
        # past:true filter is the primary selector; this is a defensive guard.
        if start_at is None or end_at is None:
            continue
        if int(start_at) > now_timestamp or int(end_at) > now_timestamp:
            continue
        tournaments_seen += 1
        upsert_tournament(db, tournament)
        db.commit()
        for event in tournament.get("events") or []:
            event_id = event.get("id")
            if event_id is None:
                continue
            events_seen += 1
            pages_for_event: set[int] = set()
            for _event_meta, record, page_number in client.iter_event_participants(
                event_id, per_page=per_page
            ):
                pages_for_event.add(page_number)
                participants_seen += 1
                linked, is_unresolved = upsert_participant(db, str(event_id), record)
                if linked and not is_unresolved:
                    linked_players_seen += 1
                    player_id = str(record["participant"].get("player", {}).get("id"))
                    if player_id in players_before:
                        previously_known_appearances += 1
                    else:
                        new_players_seen.add(player_id)
                if is_unresolved:
                    unresolved += 1
            entrant_pages += len(pages_for_event)
            db.commit()

    distinct_players_total = db.execute(
        "SELECT COUNT(*) FROM players"
    ).fetchone()[0]
    coverage = db.execute(
        "SELECT MIN(start_at), MAX(start_at) FROM tournaments WHERE start_at IS NOT NULL"
    ).fetchone()

    def format_timestamp(value: int | None) -> str | None:
        if value is None:
            return None
        return datetime.fromtimestamp(value, timezone.utc).date().isoformat()

    return CollectionStats(
        tournaments_seen=tournaments_seen,
        events_seen=events_seen,
        entrant_pages=entrant_pages,
        participants_seen=participants_seen,
        linked_players_seen=linked_players_seen,
        unresolved_participants=unresolved,
        distinct_players_total=distinct_players_total,
        new_players_this_run=len(new_players_seen),
        previously_known_appearances=previously_known_appearances,
        coverage_start=format_timestamp(coverage[0]),
        coverage_end=format_timestamp(coverage[1]),
        invalid_tournaments_pruned=invalid_tournaments_pruned,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv(
        "SMASHRANKING_INDEX_DB", "data/index/smashranking_players.sqlite3"
    ))
    parser.add_argument("--per-page", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--max-tournaments", type=int, default=None,
                        help="Limit the run for a small pilot; omit for full pagination.")
    parser.add_argument("--country-code", default=None,
                        help="Restrict discovery to a Start.gg tournament country (ISO 3166-1 alpha-2, e.g. FR).")
    args = parser.parse_args(argv)

    token = os.getenv("STARTGG_TOKEN")
    if not token:
        print("STARTGG_TOKEN is not set; no request was sent.", file=sys.stderr)
        return 2

    db = open_database(args.db)
    try:
        stats = collect_index(
            StartGGClient(token), db,
            per_page=args.per_page,
            max_tournaments=args.max_tournaments,
            country_code=args.country_code,
        )
    except (StartGGError, ValueError, sqlite3.Error) as exc:
        print(f"Index collection failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print("Start.gg player index collection complete")
    print(f"Tournament country filter: {args.country_code.upper() if args.country_code else 'ALL'}")
    print(f"Completed tournaments indexed: {stats.tournaments_seen}")
    print(f"Invalid/future tournaments pruned from cache: {stats.invalid_tournaments_pruned}")
    print(f"Ultimate events: {stats.events_seen}")
    print(f"Participants: {stats.participants_seen}")
    print(f"Linked participant appearances: {stats.linked_players_seen}")
    print(f"Distinct players in index: {stats.distinct_players_total}")
    print(f"New distinct players this run: {stats.new_players_this_run}")
    print(f"Appearances from previously indexed players: {stats.previously_known_appearances}")
    print(f"Unresolved participants: {stats.unresolved_participants}")
    print(f"Tournament date coverage (UTC): {stats.coverage_start or 'unknown'} to {stats.coverage_end or 'unknown'}")
    print(f"Database: {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
