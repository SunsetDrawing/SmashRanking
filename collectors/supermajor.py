
import json
import time
from pathlib import Path

import requests

from config.settings import (
    SUPERMAJOR_API_KEY,
    SUPERMAJOR_AUTHORIZATION,
    SUPERMAJOR_ORIGIN,
    SUPERMAJOR_REFERER,
    RANKING_YEAR,
)
from config.players import get_player
from config.identity import (
    resolve_player_identity,
    validate_supermajor_identity,
)
from config.paths import get_player_paths


# ==================================================
# CONFIGURATION
# ==================================================

API_URL = (
    "https://slpurukxtnleofuopadw.supabase.co"
    "/functions/v1/player-at-event-v2"
)

PROJECT_DIR = Path(__file__).resolve().parents[1]
EVENT_MAPPING_FILE = PROJECT_DIR / "config" / "supermajor_events.json"

REQUEST_TIMEOUT = 45
EVENT_DELAY = 0.4


# ==================================================
# SAUVEGARDE
# ==================================================

def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    temporary_path.replace(path)


# ==================================================
# CONFIGURATION SUPERMAJOR
# ==================================================

def validate_environment():
    required = {
        "SUPERMAJOR_API_KEY": SUPERMAJOR_API_KEY,
        "SUPERMAJOR_AUTHORIZATION": SUPERMAJOR_AUTHORIZATION,
        "SUPERMAJOR_ORIGIN": SUPERMAJOR_ORIGIN,
        "SUPERMAJOR_REFERER": SUPERMAJOR_REFERER,
    }

    missing = [
        name for name, value in required.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            "Variables manquantes dans .env : "
            + ", ".join(missing)
        )


def build_headers():
    return {
        "apikey": SUPERMAJOR_API_KEY,
        "Authorization": SUPERMAJOR_AUTHORIZATION,
        "Origin": SUPERMAJOR_ORIGIN,
        "Referer": SUPERMAJOR_REFERER,
        "Content-Type": "application/json",
    }


def load_event_mapping():
    if not EVENT_MAPPING_FILE.exists():
        raise FileNotFoundError(
            f"Table de correspondance introuvable : "
            f"{EVENT_MAPPING_FILE}"
        )

    with EVENT_MAPPING_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise RuntimeError(
            "Format invalide dans supermajor_events.json."
        )

    mapping = data.get("events")

    if not isinstance(mapping, dict):
        raise RuntimeError(
            "La clé 'events' doit contenir un dictionnaire."
        )

    normalized = {}

    for startgg_id, supermajor_id in mapping.items():
        startgg_id = str(startgg_id).strip()
        supermajor_id = str(supermajor_id).strip()

        if not startgg_id or not supermajor_id:
            raise RuntimeError(
                "Identifiant vide dans la table de correspondance."
            )

        if startgg_id in normalized:
            raise RuntimeError(
                f"Identifiant start.gg dupliqué : {startgg_id}"
            )

        normalized[startgg_id] = supermajor_id

    supermajor_ids = list(normalized.values())

    if len(supermajor_ids) != len(set(supermajor_ids)):
        raise RuntimeError(
            "Un identifiant Supermajor est associé à plusieurs événements."
        )

    return normalized


# ==================================================
# REQUÊTE SUPERMAJOR
# ==================================================

def fetch_event(session, event_info, player_id, supermajor_event_id):
    startgg_event_id = str(event_info["eventId"])

    payload = {
        "playerId": player_id,
        "eventId": supermajor_event_id,
        "limitToOldRankings": False,
    }

    response = session.post(
        API_URL,
        json=payload,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    data = response.json()

    if "data" not in data:
        raise RuntimeError(
            "Réponse Supermajor sans clé data."
        )

    result = data["data"]

    event = result.get("event") or {}
    player = result.get("player") or {}
    matches = result.get("matches")

    if not isinstance(matches, list):
        raise RuntimeError(
            "La réponse ne contient pas une liste matches valide."
        )

    returned_player_id = player.get("player_id")
    returned_event_id = event.get("event_id")

    if returned_player_id != player_id:
        raise RuntimeError(
            f"Joueur inattendu : {returned_player_id}"
        )

    if returned_event_id != supermajor_event_id:
        raise RuntimeError(
            f"Événement inattendu : {returned_event_id}"
        )

    return {
        "startgg_event_id": startgg_event_id,
        "supermajor_event_id": supermajor_event_id,
        "tournament_startgg": event_info["tournament"],
        "event_startgg": event_info["event"],
        "event": event,
        "player": player,
        "matches": matches,
        "match_count": len(matches),
    }


# ==================================================
# COLLECTE
# ==================================================

def collect_supermajor(player, year=None):
    if year is None:
        year = RANKING_YEAR

    validate_environment()

    # Résolution et validation de l'identité.
    identity = resolve_player_identity(player)
    validate_supermajor_identity(identity)

    player_id = identity["supermajor_player_id"]

    # Chemins propres au joueur.
    paths = get_player_paths(player.tag, year)
    paths.create_directories()

    if not paths.event_entrants.exists():
        raise FileNotFoundError(
            "Archive des inscriptions introuvable : "
            f"{paths.event_entrants}"
        )

    with paths.event_entrants.open("r", encoding="utf-8") as file:
        events = json.load(file)

    if not isinstance(events, list):
        raise RuntimeError(
            "L'archive des inscriptions doit être une liste."
        )

    mapping = load_event_mapping()

    results = []
    errors = []

    print("=" * 60)
    print("SMASH RANKING - SUPERMAJOR COLLECTOR")
    print("=" * 60)

    print(f"Joueur : {player.tag}")
    print(f"Supermajor ID : {player_id}")
    print(f"Année : {year}")
    print(f"Événements start.gg : {len(events)}")
    print(f"Correspondances disponibles : {len(mapping)}")

    with requests.Session() as session:
        session.headers.update(build_headers())

        for index, event_info in enumerate(events, start=1):
            startgg_event_id = str(event_info["eventId"])
            tournament = event_info["tournament"]
            event_name = event_info["event"]

            print(
                f"\n[{index}/{len(events)}] "
                f"{tournament} — {event_name}"
            )

            supermajor_event_id = mapping.get(startgg_event_id)

            if supermajor_event_id is None:
                message = (
                    "Aucun identifiant Supermajor dans "
                    "la table de correspondance."
                )

                print(f"  NON MAPPÉ : {message}")

                errors.append({
                    "eventId": startgg_event_id,
                    "tournament": tournament,
                    "event": event_name,
                    "error": "SUPERMAJOR_MAPPING_MISSING",
                    "details": message,
                })

            else:
                try:
                    result = fetch_event(
                        session=session,
                        event_info=event_info,
                        player_id=player_id,
                        supermajor_event_id=supermajor_event_id,
                    )

                    results.append(result)

                    print(
                        f"  Matchs récupérés : "
                        f"{result['match_count']}"
                    )

                except Exception as error:
                    print(f"  ERREUR : {error}")

                    errors.append({
                        "eventId": startgg_event_id,
                        "supermajorEventId": supermajor_event_id,
                        "tournament": tournament,
                        "event": event_name,
                        "error": str(error),
                    })

            # Sauvegarde progressive.
            save_json(paths.supermajor, results)
            save_json(paths.supermajor_errors, errors)

            time.sleep(EVENT_DELAY)

    # ==================================================
    # BILAN
    # ==================================================

    total_matches = sum(
        event["match_count"]
        for event in results
    )

    total_uf = sum(
        match.get("upset_factor") or 0
        for event in results
        for match in event["matches"]
    )

    eligible_matches = [
        match
        for event in results
        for match in event["matches"]
        if (match.get("upset_factor") or 0) >= 2
    ]

    uf_points = sum(
        match["upset_factor"] * 10
        for match in eligible_matches
    )

    print("\n" + "=" * 60)
    print("BILAN FINAL")
    print("=" * 60)

    print(f"Événements examinés : {len(events)}")
    print(f"Événements récupérés : {len(results)}")
    print(f"Événements en erreur ou non mappés : {len(errors)}")
    print(f"Matchs récupérés : {total_matches}")
    print(f"Somme totale des UF : {total_uf}")
    print(f"Matchs avec UF >= 2 : {len(eligible_matches)}")
    print(f"Points UF bruts : {uf_points}")

    print(f"\nDonnées : {paths.supermajor}")
    print(f"Erreurs : {paths.supermajor_errors}")

    return results


# ==================================================
# POINT D'ENTRÉE
# ==================================================

def main():
    player = get_player("SUNSET")
    return collect_supermajor(player, RANKING_YEAR)


if __name__ == "__main__":
    main()
