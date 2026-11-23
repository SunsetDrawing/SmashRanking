
import json
import time
import requests

from config.settings import (
    STARTGG_TOKEN,
    STARTGG_API_URL,
    EVENT_ENTRANTS_FILE,
    EVENT_SETS_FILE,
)

# ============================================================
# CONFIGURATION
# ============================================================

TOKEN = STARTGG_TOKEN
API_URL = STARTGG_API_URL

PER_PAGE = 50

MAX_ATTEMPTS = 3
RETRY_DELAY = 3
PAGE_DELAY = 0.2
EVENT_DELAY = 0.3

OUTPUT_FILE = EVENT_SETS_FILE
ERROR_FILE = OUTPUT_FILE.parent / "event_sets_errors_2026.json"

if not TOKEN:
    raise SystemExit(
        "Token STARTGG_TOKEN introuvable dans le fichier .env"
    )

# ============================================================
# SESSION API
# ============================================================

session = requests.Session()

session.headers.update({
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json",
})

# ============================================================
# REQUÊTE GRAPHQL
# ============================================================

QUERY = """
query GetEventSets(
    $eventId: ID!,
    $entrantId: ID!,
    $page: Int!,
    $perPage: Int!
) {
    event(id: $eventId) {
        id
        name
        numEntrants

        sets(
            page: $page
            perPage: $perPage
            filters: {
                entrantIds: [$entrantId]
                state: [3]
            }
        ) {
            pageInfo {
                total
                totalPages
                page
                perPage
            }

            nodes {
                id
                displayScore
                winnerId
                completedAt
                fullRoundText

                slots {
                    entrant {
                        id
                        name
                        initialSeedNum

                        standing {
                            placement
                        }
                    }
                }
            }
        }
    }
}
"""


# ============================================================
# REQUÊTE API
# ============================================================

def api_request(event_id, entrant_id, page):
    """
    Récupère une page de sets d'un événement.
    Gère les erreurs réseau et les limitations HTTP 429.
    """

    payload = {
        "query": QUERY,
        "variables": {
            "eventId": event_id,
            "entrantId": entrant_id,
            "page": page,
            "perPage": PER_PAGE,
        },
    }

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:
            response = session.post(
                API_URL,
                json=payload,
                timeout=45,
            )

            if response.status_code == 429:
                print(
                    f"Limite API atteinte "
                    f"(tentative {attempt}/{MAX_ATTEMPTS})."
                )

                if attempt < MAX_ATTEMPTS:
                    time.sleep(10)
                    continue

                raise RuntimeError(
                    "Limite API persistante (HTTP 429)."
                )

            response.raise_for_status()

            result = response.json()

            if result.get("errors"):
                messages = [
                    error.get("message", "Erreur GraphQL inconnue")
                    for error in result["errors"]
                ]

                raise RuntimeError("; ".join(messages))

            data = result.get("data") or {}
            event = data.get("event")

            if event is None:
                raise RuntimeError(
                    f"Événement {event_id} introuvable."
                )

            return event

        except requests.RequestException as error:

            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    f"Erreur réseau : {error}"
                ) from error

            print(
                f"Erreur réseau "
                f"(tentative {attempt}/{MAX_ATTEMPTS})."
            )

            time.sleep(RETRY_DELAY)

    raise RuntimeError(
        f"Impossible de récupérer la page {page} "
        f"de l'événement {event_id}."
    )


# ============================================================
# RÉCUPÉRATION D'UNE PAGE
# ============================================================

def fetch_page(event_id, entrant_id, page, expected_total):
    """
    Récupère une page et réessaie si elle est vide
    alors que des sets sont attendus.
    """

    for attempt in range(1, MAX_ATTEMPTS + 1):

        event = api_request(
            event_id,
            entrant_id,
            page,
        )

        connection = event.get("sets") or {}
        nodes = connection.get("nodes") or []

        if nodes or expected_total == 0:
            return event

        print(
            f"  Page {page} vide "
            f"(tentative {attempt}/{MAX_ATTEMPTS})."
        )

        if attempt < MAX_ATTEMPTS:
            time.sleep(RETRY_DELAY)

    raise RuntimeError(
        f"Page {page} toujours vide après "
        f"{MAX_ATTEMPTS} tentatives."
    )


# ============================================================
# COLLECTE D'UN ÉVÉNEMENT
# ============================================================

def fetch_event(event_info):

    event_id = event_info["eventId"]
    entrant_id = event_info["entrantId"]

    first_page = api_request(
        event_id,
        entrant_id,
        1,
    )

    connection = first_page.get("sets") or {}
    page_info = connection.get("pageInfo") or {}

    total_sets = page_info.get("total")
    total_pages = page_info.get("totalPages")

    if total_sets is None:
        raise RuntimeError(
            "Nombre total de sets absent de la réponse API."
        )

    total_sets = int(total_sets)
    total_pages = int(total_pages or 1)

    if total_pages < 1:
        total_pages = 1

    all_sets = {}

    # --------------------------------------------------------
    # PAGE 1
    # --------------------------------------------------------

    first_nodes = connection.get("nodes") or []

    if total_sets > 0 and not first_nodes:
        first_page = fetch_page(
            event_id,
            entrant_id,
            1,
            total_sets,
        )

        connection = first_page.get("sets") or {}
        first_nodes = connection.get("nodes") or []

    for set_data in first_nodes:
        all_sets[str(set_data["id"])] = set_data

    # --------------------------------------------------------
    # PAGES SUIVANTES
    # --------------------------------------------------------

    for page in range(2, total_pages + 1):

        data = fetch_page(
            event_id,
            entrant_id,
            page,
            total_sets,
        )

        page_connection = data.get("sets") or {}
        nodes = page_connection.get("nodes") or []

        print(
            f"  Page {page}/{total_pages} "
            f"| Reçus : {len(nodes)}"
        )

        for set_data in nodes:
            all_sets[str(set_data["id"])] = set_data

        if page < total_pages:
            time.sleep(PAGE_DELAY)

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    retrieved = len(all_sets)

    if retrieved != total_sets:
        raise RuntimeError(
            f"Collecte incomplète : "
            f"{retrieved} sets uniques sur "
            f"{total_sets} annoncés."
        )

    # --------------------------------------------------------
    # RÉSULTAT
    # --------------------------------------------------------

    return {
        "eventId": event_id,
        "entrantId": entrant_id,
        "tournament": event_info["tournament"],
        "event": first_page["name"],
        "numEntrants": first_page["numEntrants"],
        "totalSets": total_sets,
        "sets": list(all_sets.values()),
    }


# ============================================================
# EXPORT JSON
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
# COLLECTE GLOBALE
# ============================================================

def main():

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
    print("       SMASH RANKING - EVENT SETS COLLECTOR")
    print("=" * 50)

    print(f"\n{len(events)} événements à traiter.\n")

    for index, event in enumerate(events, start=1):

        print(
            f"[{index}/{len(events)}] "
            f"{event['tournament']} — {event['event']}"
        )

        try:
            result = fetch_event(event)

            retrieved = len(result["sets"])
            expected = result["totalSets"]

            print(
                f"  Matchs récupérés : "
                f"{retrieved}/{expected}"
            )

            results.append(result)

        except Exception as error:

            print(f"  ERREUR : {error}")

            errors.append({
                "eventId": event["eventId"],
                "tournament": event["tournament"],
                "event": event["event"],
                "error": str(error),
            })

        time.sleep(EVENT_DELAY)

    # --------------------------------------------------------
    # EXPORTS
    # --------------------------------------------------------

    save_json(OUTPUT_FILE, results)
    save_json(ERROR_FILE, errors)

    # --------------------------------------------------------
    # BILAN
    # --------------------------------------------------------

    total_matches = sum(
        len(event["sets"])
        for event in results
    )

    print("\n" + "=" * 50)
    print("                  BILAN")
    print("=" * 50)

    print(f"Événements à traiter : {len(events)}")
    print(f"Événements récupérés : {len(results)}")
    print(f"Événements en erreur : {len(errors)}")
    print(f"Total des matchs : {total_matches}")

    print(f"\nFichier généré : {OUTPUT_FILE}")
    print(f"Fichier des erreurs : {ERROR_FILE}")

    if errors:

        print("\nÉvénements à reprendre :")

        for error in errors:
            print(
                f"- {error['tournament']} — "
                f"{error['event']} : {error['error']}"
            )

        print(
            "\nATTENTION : la collecte globale "
            "n'est pas entièrement validée."
        )

    else:
        print(
            "\nSUCCÈS : tous les événements "
            "ont été récupérés intégralement."
        )


if __name__ == "__main__":
    main()
