
import json
import time
import requests

from config.settings import (
    SUPERMAJOR_API_KEY,
    SUPERMAJOR_AUTHORIZATION,
    SUPERMAJOR_ORIGIN,
    SUPERMAJOR_REFERER,
    SUPERMAJOR_PLAYER_ID,
    EVENT_ENTRANTS_FILE,
    SUPERMAJOR_FILE,
    SUPERMAJOR_ERRORS_FILE,
)

# ==================================================
# CONFIGURATION
# ==================================================

API_URL = (
    "https://slpurukxtnleofuopadw.supabase.co"
    "/functions/v1/player-at-event-v2"
)

PLAYER_ID = SUPERMAJOR_PLAYER_ID

HEADERS = {
    "apikey": SUPERMAJOR_API_KEY,
    "Authorization": SUPERMAJOR_AUTHORIZATION,
    "Origin": SUPERMAJOR_ORIGIN,
    "Referer": SUPERMAJOR_REFERER,
    "Content-Type": "application/json",
}

# ==================================================
# SAUVEGARDE
# ==================================================

def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


# ==================================================
# REQUÊTE SUPERMAJOR
# ==================================================

def fetch_event(session, event_info):
    startgg_event_id = str(event_info["eventId"])
    supermajor_event_id = "S" + startgg_event_id

    payload = {
        "playerId": PLAYER_ID,
        "eventId": supermajor_event_id,
        "limitToOldRankings": False,
    }

    response = session.post(
        API_URL,
        headers=HEADERS,
        json=payload,
        timeout=45,
    )

    response.raise_for_status()

    data = response.json()

    if "data" not in data:
        raise RuntimeError("Réponse sans clé data")

    result = data["data"]

    event = result.get("event") or {}
    player = result.get("player") or {}
    matches = result.get("matches")

    if matches is None:
        raise RuntimeError(
            "La réponse ne contient pas de liste matches"
        )

    if not isinstance(matches, list):
        raise RuntimeError(
            "Le champ matches n'est pas une liste"
        )

    returned_player_id = player.get("player_id")
    returned_event_id = event.get("event_id")

    if returned_player_id != PLAYER_ID:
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

def main():
    if not EVENT_ENTRANTS_FILE.exists():
        raise FileNotFoundError(
            f"Fichier introuvable : {EVENT_ENTRANTS_FILE}"
        )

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

    with open(EVENT_ENTRANTS_FILE, "r", encoding="utf-8") as file:
        events = json.load(file)

    results = []
    errors = []

    print("=" * 50)
    print("       SMASH RANKING - SUPERMAJOR COLLECTOR")
    print("=" * 50)

    print(f"\n{len(events)} événements à traiter.")
    print(f"Joueur : {PLAYER_ID}\n")

    with requests.Session() as session:

        for index, event_info in enumerate(events, start=1):
            tournament = event_info["tournament"]
            event_name = event_info["event"]

            print(
                f"[{index}/{len(events)}] "
                f"{tournament} — {event_name}"
            )

            try:
                result = fetch_event(session, event_info)
                results.append(result)

                print(
                    f"  Matchs récupérés : "
                    f"{result['match_count']}"
                )

            except Exception as error:
                print(f"  ERREUR : {error}")

                errors.append({
                    "eventId": event_info["eventId"],
                    "tournament": tournament,
                    "event": event_name,
                    "error": str(error),
                })

            # Sauvegarde progressive après chaque événement
            save_json(SUPERMAJOR_FILE, results)
            save_json(SUPERMAJOR_ERRORS_FILE, errors)

            time.sleep(0.4)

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

    print("\n" + "=" * 50)
    print("                  BILAN FINAL")
    print("=" * 50)

    print(f"Événements traités : {len(events)}")
    print(f"Événements récupérés : {len(results)}")
    print(f"Événements en erreur : {len(errors)}")
    print(f"Matchs récupérés : {total_matches}")
    print(f"Somme totale des UF : {total_uf}")
    print(f"Matchs avec UF >= 2 : {len(eligible_matches)}")
    print(f"Points UF : {uf_points}")

    print(f"\nDonnées : {SUPERMAJOR_FILE}")
    print(f"Erreurs : {SUPERMAJOR_ERRORS_FILE}")


if __name__ == "__main__":
    main()
