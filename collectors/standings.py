
import json
import time
import requests

from config.settings import (
    STARTGG_TOKEN,
    STARTGG_API_URL,
    EVENT_ENTRANTS_FILE,
    STANDINGS_FILE,
)

# ============================================================
# CONFIGURATION
# ============================================================

PER_PAGE = 50

QUERY = """
query GetEventStandings($eventId: ID!, $page: Int!, $perPage: Int!) {
    event(id: $eventId) {
        id
        name
        numEntrants
        standings(query: {
            page: $page
            perPage: $perPage
        }) {
            pageInfo {
                total
                totalPages
                page
                perPage
            }
            nodes {
                placement
                entrant {
                    id
                    name
                    initialSeedNum
                    isDisqualified
                }
            }
        }
    }
}
"""

# ============================================================
# CONNEXION API
# ============================================================

def api_request(session, event_id, page):

    payload = {
        "query": QUERY,
        "variables": {
            "eventId": event_id,
            "page": page,
            "perPage": PER_PAGE,
        },
    }

    response = session.post(
        STARTGG_API_URL,
        json=payload,
        timeout=45,
    )

    response.raise_for_status()

    result = response.json()

    if result.get("errors"):
        messages = [
            error["message"]
            for error in result["errors"]
        ]
        raise RuntimeError("; ".join(messages))

    data = result.get("data") or {}
    return data.get("event")


# ============================================================
# RÉCUPÉRATION D'UN ÉVÉNEMENT
# ============================================================

def fetch_event(session, event_info):

    event_id = str(event_info["eventId"])

    first_page = api_request(session, event_id, 1)

    if first_page is None:
        raise RuntimeError(
            f"Événement {event_id} introuvable"
        )

    connection = first_page["standings"]
    page_info = connection["pageInfo"]

    standings = list(connection["nodes"])
    total_pages = page_info["totalPages"] or 1
    expected_total = page_info["total"]

    for page in range(2, total_pages + 1):

        data = api_request(session, event_id, page)

        if data is None:
            raise RuntimeError(
                f"Événement {event_id} introuvable page {page}"
            )

        page_data = data["standings"]
        nodes = page_data["nodes"]

        if not nodes:
            raise RuntimeError(
                f"Page {page} vide pour l'événement {event_id}"
            )

        standings.extend(nodes)
        time.sleep(0.2)

    if len(standings) != expected_total:
        raise RuntimeError(
            f"Classement incomplet : "
            f"{len(standings)}/{expected_total}"
        )

    return {
        "eventId": event_id,
        "event": first_page["name"],
        "tournament": event_info["tournament"],
        "numEntrants": first_page["numEntrants"],
        "totalStandings": expected_total,
        "standings": standings,
    }


# ============================================================
# SAUVEGARDE
# ============================================================

def save_json(path, data):

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
        )


# ============================================================
# COLLECTE
# ============================================================

def main():

    if not STARTGG_TOKEN:
        raise RuntimeError(
            "Token STARTGG_TOKEN introuvable dans .env"
        )

    if not EVENT_ENTRANTS_FILE.exists():
        raise FileNotFoundError(
            f"Fichier introuvable : {EVENT_ENTRANTS_FILE}"
        )

    with EVENT_ENTRANTS_FILE.open(
        "r",
        encoding="utf-8",
    ) as file:
        events = json.load(file)

    results = []
    errors = []

    print("=" * 50)
    print("       SMASH RANKING - STANDINGS COLLECTOR")
    print("=" * 50)

    print(f"\n{len(events)} événements à traiter.\n")

    with requests.Session() as session:

        session.headers.update({
            "Authorization": f"Bearer {STARTGG_TOKEN}",
            "Content-Type": "application/json",
        })

        for index, event in enumerate(events, start=1):

            name = event["tournament"]
            event_name = event["event"]

            print(
                f"[{index}/{len(events)}] "
                f"{name} — {event_name}"
            )

            try:
                result = fetch_event(session, event)

                retrieved = len(result["standings"])
                expected = result["totalStandings"]

                print(
                    f"  Classements : {retrieved}/{expected}"
                )

                results.append(result)

            except Exception as error:

                print(f"  ERREUR : {error}")

                errors.append({
                    "eventId": event["eventId"],
                    "tournament": name,
                    "event": event_name,
                    "error": str(error),
                })

            # Sauvegarde progressive
            save_json(STANDINGS_FILE, results)

            time.sleep(0.3)

    # ========================================================
    # BILAN
    # ========================================================

    print("\n" + "=" * 50)
    print("                  BILAN")
    print("=" * 50)

    print(f"Événements à traiter : {len(events)}")
    print(f"Événements récupérés : {len(results)}")
    print(f"Événements en erreur : {len(errors)}")

    total_standings = sum(
        len(event["standings"])
        for event in results
    )

    print(f"Classements récupérés : {total_standings}")
    print(f"\nFichier généré : {STANDINGS_FILE}")

    if errors:
        print("\nÉvénements à reprendre :")

        for error in errors:
            print(
                f"- {error['tournament']} — "
                f"{error['event']} : {error['error']}"
            )

    else:
        print("\nSUCCÈS : tous les classements ont été récupérés.")


if __name__ == "__main__":
    main()
