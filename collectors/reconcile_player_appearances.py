"""Reconcile user.events collection with appearances in the persistent player index."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from config.settings import STARTGG_TOKEN, STARTGG_API_URL

PER_PAGE = 50
QUERY = """
query GetIndexedPlayerEvent($eventId: ID!, $page: Int!, $perPage: Int!) {
  event(id: $eventId) {
    id name numEntrants isOnline
    videogame { id name }
    tournament { name startAt isOnline }
    entrants(query: { page: $page, perPage: $perPage }) {
      pageInfo { total totalPages page }
      nodes {
        id name
        standing { placement }
        participants { id gamerTag prefix player { id } }
      }
    }
  }
}
"""


def _fetch_event_page(session: requests.Session, event_id: str, page: int) -> dict[str, Any]:
    variables = {"eventId": event_id, "page": page, "perPage": PER_PAGE}
    for attempt in range(1, 4):
        try:
            response = session.post(
                STARTGG_API_URL,
                json={"query": QUERY, "variables": variables},
                timeout=45,
            )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 3:
                    response.raise_for_status()
                time.sleep(3 * attempt)
                continue
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 * attempt)
            continue
        if payload.get("errors"):
            raise RuntimeError(f"Start.gg GraphQL error: {payload['errors']}")
        event = (payload.get("data") or {}).get("event")
        if not isinstance(event, dict):
            raise RuntimeError(f"Start.gg n'a pas retourné l'événement {event_id}.")
        return event
    raise RuntimeError(f"Impossible de récupérer l'événement {event_id}.")


def _resolve_num_entrants(event_num_entrants: Any, page_total: Any, entrants_seen: int) -> Any:
    """Resolve a complete entrant count, falling back to fully paginated nodes."""
    if event_num_entrants is not None:
        return event_num_entrants
    if page_total is not None:
        return page_total
    return entrants_seen if entrants_seen > 0 else None


def load_supermajor_fallbacks(
    path: str | Path,
    expected_player_id: str,
) -> dict[str, dict[str, Any]]:
    """Load placements/counts only from a validated Supermajor player export."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Export Supermajor introuvable : {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise RuntimeError("Schéma d'export Supermajor invalide.")
    if payload.get("source") != "supermajor":
        raise RuntimeError("Source inattendue pour l'export Supermajor.")
    if str(payload.get("supermajor_player_id")) != str(expected_player_id):
        raise RuntimeError("L'identifiant joueur de l'export Supermajor ne correspond pas.")
    events = payload.get("events")
    if not isinstance(events, list):
        raise RuntimeError("La liste d'événements Supermajor est absente ou invalide.")

    fallbacks: dict[str, dict[str, Any]] = {}
    for item in events:
        if not isinstance(item, dict):
            raise RuntimeError("Un événement Supermajor n'est pas un objet.")
        startgg_event_id = str(item.get("startgg_event_id", "")).strip()
        supermajor_event_id = str(item.get("supermajor_event_id", "")).strip()
        event = item.get("event") or {}
        player = item.get("player") or {}
        if not startgg_event_id or not supermajor_event_id:
            raise RuntimeError("Un événement Supermajor ne possède pas ses deux identifiants.")
        if str(event.get("event_id")) != supermajor_event_id:
            raise RuntimeError(f"Identifiant d'événement Supermajor incohérent pour {startgg_event_id}.")
        if str(player.get("player_id")) != str(expected_player_id):
            raise RuntimeError(f"L'événement {startgg_event_id} appartient à un autre joueur Supermajor.")
        if str(player.get("event_id")) != supermajor_event_id:
            raise RuntimeError(f"L'identifiant d'événement du joueur est incohérent pour {startgg_event_id}.")
        if startgg_event_id in fallbacks:
            raise RuntimeError(f"Événement Supermajor dupliqué : {startgg_event_id}.")
        fallbacks[startgg_event_id] = {
            "placement": player.get("placement"),
            "numEntrants": event.get("num_entrants"),
            "supermajor_event_id": supermajor_event_id,
        }
    return fallbacks


def apply_supermajor_fallback(
    record: dict[str, Any],
    fallback: dict[str, Any] | None,
) -> dict[str, Any]:
    """Fill only missing Start.gg fields, preserving source provenance."""
    merged = dict(record)
    if fallback is None:
        return merged
    if merged.get("placement") is None and fallback.get("placement") is not None:
        merged["placement"] = fallback["placement"]
        merged["placement_source"] = "supermajor"
    elif merged.get("placement") is not None:
        merged.setdefault("placement_source", "startgg")
    if merged.get("numEntrants") is None and fallback.get("numEntrants") is not None:
        merged["numEntrants"] = fallback["numEntrants"]
        merged["numEntrants_source"] = "supermajor"
    elif merged.get("numEntrants") is not None:
        merged.setdefault("numEntrants_source", "startgg")
    merged["supermajor_event_id"] = fallback.get("supermajor_event_id")
    return merged


def reconcile_indexed_appearances(
    player_id: str | int,
    year: int,
    index_db: str | Path,
    records: list[dict[str, Any]],
    supermajor_file: str | Path | None = None,
    supermajor_player_id: str | None = None,
) -> list[dict[str, Any]]:
    """Reconcile indexed appearances, using verified Supermajor data for missing fields."""
    if not STARTGG_TOKEN:
        raise RuntimeError("STARTGG_TOKEN absent de la configuration.")
    db_path = Path(index_db)
    if not db_path.is_file():
        raise FileNotFoundError(f"Index Start.gg introuvable : {db_path}")

    db = sqlite3.connect(db_path)
    try:
        indexed = db.execute(
            """
            SELECT a.event_id, t.name, t.start_at
            FROM player_appearances a
            JOIN events e ON e.event_id = a.event_id
            JOIN tournaments t ON t.tournament_id = e.tournament_id
            WHERE a.player_id = ?
            ORDER BY t.start_at, a.event_id
            """,
            (str(player_id),),
        ).fetchall()
    finally:
        db.close()

    supermajor_fallbacks = {}
    if supermajor_file is not None:
        if not supermajor_player_id:
            raise ValueError("supermajor_player_id est requis avec supermajor_file.")
        supermajor_fallbacks = load_supermajor_fallbacks(
            supermajor_file, supermajor_player_id
        )

    by_event = {str(item["eventId"]): dict(item) for item in records}
    targets = []
    for event_id, tournament_name, start_at in indexed:
        if start_at is None:
            continue
        if datetime.fromtimestamp(int(start_at), timezone.utc).year != year:
            continue
        event_id = str(event_id)
        existing = by_event.get(event_id)
        if existing is None or existing.get("placement") is None or existing.get("numEntrants") is None:
            targets.append((event_id, tournament_name))

    if not targets:
        print("Index reconciliation: no missing or incomplete indexed appearances.")
        return list(by_event.values())

    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {STARTGG_TOKEN}",
        "Content-Type": "application/json",
    })
    recovered = []
    failures = []
    try:
        for event_id, indexed_tournament in targets:
            try:
                page = 1
                total_pages = None
                event_meta = None
                matches = []
                entrants_seen = 0
                while total_pages is None or page <= total_pages:
                    event = _fetch_event_page(session, event_id, page)
                    event_meta = event
                    connection = event.get("entrants") or {}
                    page_info = connection.get("pageInfo") or {}
                    if page_info.get("page") != page or page_info.get("totalPages") is None:
                        raise RuntimeError(f"Pagination invalide pour l'événement {event_id}.")
                    total_pages = int(page_info["totalPages"])
                    entrant_total = page_info.get("total")
                    nodes = connection.get("nodes") or []
                    entrants_seen += len(nodes)
                    for entrant in nodes:
                        participants = entrant.get("participants") or []
                        if any(
                            str((participant.get("player") or {}).get("id")) == str(player_id)
                            for participant in participants
                        ):
                            matches.append(entrant)
                    page += 1
    
                if len(matches) != 1:
                    raise RuntimeError(
                        f"Événement {event_id}: une inscription unique était attendue "
                        f"pour player.id={player_id}, {len(matches)} trouvée(s)."
                    )
    
                tournament = event_meta.get("tournament") or {}
                videogame = event_meta.get("videogame") or {}
                start_at = tournament.get("startAt")
                if start_at is None or datetime.fromtimestamp(
                    int(start_at), timezone.utc
                ).year != year:
                    raise RuntimeError(f"Date incohérente pour l'événement {event_id}.")
                if str(videogame.get("id")) != "1386":
                    raise RuntimeError(f"L'événement {event_id} n'est pas un événement Ultimate.")
    
                entrant = matches[0]
                record = {
                    **(by_event.get(event_id) or {}),
                    "eventId": event_id,
                    "tournament": tournament.get("name") or indexed_tournament,
                    "event": event_meta.get("name"),
                    "entrantId": entrant.get("id"),
                    "entrantName": entrant.get("name"),
                    "seed": None,
                    "placement": (
                        (entrant.get("standing") or {}).get("placement")
                        if (entrant.get("standing") or {}).get("placement") is not None
                        else (by_event.get(event_id) or {}).get("placement")
                    ),
                    "numEntrants": (
                        _resolve_num_entrants(event_meta.get("numEntrants"), entrant_total, entrants_seen)
                        or (by_event.get(event_id) or {}).get("numEntrants")
                    ),
                    "isOnline": (
                        event_meta.get("isOnline")
                        if event_meta.get("isOnline") is not None
                        else tournament.get("isOnline")
                    ),
                    "videogame": videogame.get("name"),
                    "recovered_from_player_index": True,
                }
                record = apply_supermajor_fallback(record, supermajor_fallbacks.get(event_id))
                if record["placement"] is None:
                    raise RuntimeError(
                        f"Événement {event_id}: placement absent pour l'inscription "
                        f"{record['entrantName']!r} (entrant.id={record['entrantId']}). "
                        "Start.gg et Supermajor ne fournissent pas de placement exploitable."
                    )
                if record["numEntrants"] is None or int(record["numEntrants"]) < 1:
                    raise RuntimeError(
                        f"Événement {event_id}: nombre d'inscrits absent ou invalide "
                        f"(event.numEntrants={event_meta.get('numEntrants')!r}, "
                        f"entrants.pageInfo.total={entrant_total!r}, "
                        f"entrants récupérés={entrants_seen})."
                    )
                recovered.append(record)
                print(
                    f"Index reconciliation: reconciled {event_id} "
                    f"({record['event']}) — {record['placement']}/{record['numEntrants']} "
                    f"[placement={record.get('placement_source', 'startgg')}, "
                    f"participants={record.get('numEntrants_source', 'startgg')}]"
                )
            except Exception as exc:
                failures.append((event_id, str(exc)))
                print("Index reconciliation error for " + event_id + ": " + str(exc))
                continue

    finally:
        session.close()

    if failures:
        summary = "; ".join(event_id + ": " + message for event_id, message in failures)
        raise RuntimeError("Incomplete index reconciliation: " + summary)

    merged_by_event = dict(by_event)
    for record in recovered:
        merged_by_event[str(record["eventId"])] = record
    merged = list(merged_by_event.values())
    merged.sort(key=lambda item: str(item["eventId"]), reverse=True)
    ids = [str(item["eventId"]) for item in merged]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Doublon d'événement après réconciliation.")
    print(f"Index reconciliation: {len(recovered)} additional appearance(s) recovered.")
    return merged
