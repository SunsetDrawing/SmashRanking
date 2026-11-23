
import json
import time
from datetime import datetime, timezone

import requests

from config.settings import (
    STARTGG_TOKEN,
    STARTGG_API_URL,
    STARTGG_USER_ID,
    RANKING_YEAR,
    EVENT_ENTRANTS_FILE,
)


# Identifiant start.gg de Super Smash Bros. Ultimate.
VIDEOGAME_ID = 1386

PER_PAGE = 50
MAX_RETRIES = 3

# Fichier candidat : l'archive officielle reste protégée.
CANDIDATE_FILE = EVENT_ENTRANTS_FILE.with_name(
    f"event_entrants_{RANKING_YEAR}.candidate.json"
)


QUERY = """
query GetUserEvents($userId: ID!, $page: Int!, $perPage: Int!) {
    user(id: $userId) {
        id
        events(query: {
            page: $page
            perPage: $perPage
            filter: {
                videogameId: [1386]
            }
        }) {
            pageInfo {
                total
                totalPages
                page
                perPage
            }
            nodes {
                id
                name
                startAt
                numEntrants
                isOnline
                videogame {
                    id
                    name
                }
                tournament {
                    id
                    name
                    startAt
                    endAt
                    isOnline
                }
                userEntrant(userId: $userId) {
                    id
                    name
                    initialSeedNum
                    isDisqualified
                    standing {
                        placement
                    }
                }
            }
        }
    }
}
"""


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

    temporary_path.replace(path)


def get_year(timestamp):
    if not timestamp:
        return None

    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    ).year


def request_page(session, page):
    payload = {
        "query": QUERY,
        "variables": {
            "userId": str(STARTGG_USER_ID),
            "page": page,
            "perPage": PER_PAGE,
        },
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.post(
                STARTGG_API_URL,
                json=payload,
                timeout=45,
            )

            if response.status_code == 429:
                wait = 5 * attempt
                print(f"Limite API atteinte. Pause de {wait}s...")
                time.sleep(wait)
                continue

            if response.status_code >= 500:
                wait = 3 * attempt
                print(
                    f"Erreur serveur HTTP {response.status_code}. "
                    f"Nouvelle tentative dans {wait}s..."
                )
                time.sleep(wait)
                continue

            response.raise_for_status()

            result = response.json()

            if result.get("errors"):
                raise RuntimeError(
                    json.dumps(result["errors"], indent=2)
                )

            data = result.get("data") or {}
            user = data.get("user")

            if not user:
                raise RuntimeError(
                    "La réponse start.gg ne contient pas l'utilisateur."
                )

            return user

        except requests.RequestException:
            if attempt == MAX_RETRIES:
                raise

            time.sleep(3 * attempt)

    raise RuntimeError(
        f"Impossible de récupérer la page {page}."
    )


def load_existing_reference():
    if not EVENT_ENTRANTS_FILE.exists():
        raise RuntimeError(
            "Archive officielle introuvable : "
            f"{EVENT_ENTRANTS_FILE}\n"
            "Le pipeline est interrompu par sécurité."
        )

    with EVENT_ENTRANTS_FILE.open("r", encoding="utf-8") as file:
        reference = json.load(file)

    if not isinstance(reference, list) or not reference:
        raise RuntimeError(
            "L'archive officielle est vide ou invalide."
        )

    return reference


def index_by_event_id(records, source_name):
    indexed = {}

    for item in records:
        if not isinstance(item, dict) or "eventId" not in item:
            raise RuntimeError(
                f"Enregistrement invalide dans {source_name}."
            )

        event_id = str(item["eventId"])

        if event_id in indexed:
            raise RuntimeError(
                f"Événement dupliqué dans {source_name} : {event_id}"
            )

        indexed[event_id] = item

    return indexed


def compare_reference(candidate, reference):
    old_by_id = index_by_event_id(
        reference,
        "l'archive officielle",
    )
    new_by_id = index_by_event_id(
        candidate,
        "le fichier candidat",
    )

    old_ids = set(old_by_id)
    new_ids = set(new_by_id)

    missing = sorted(old_ids - new_ids)
    added = sorted(new_ids - old_ids)

    modified = []

    for event_id in sorted(old_ids & new_ids):
        old_record = old_by_id[event_id]
        new_record = new_by_id[event_id]

        if old_record != new_record:
            changed_fields = sorted(
                key
                for key in set(old_record) | set(new_record)
                if old_record.get(key) != new_record.get(key)
            )

            modified.append({
                "eventId": event_id,
                "fields": changed_fields,
            })

    print("\n========== COMPARAISON STRICTE ==========")
    print("Événements dans l'archive officielle :", len(old_ids))
    print("Événements dans le candidat :", len(new_ids))
    print("Événements manquants :", len(missing))
    print("Nouveaux événements :", len(added))
    print("Événements modifiés :", len(modified))

    if missing:
        print("\nÉVÉNEMENTS MANQUANTS :")
        for event_id in missing:
            print("-", event_id)

    if added:
        print("\nNOUVEAUX ÉVÉNEMENTS :")
        for event_id in added:
            print("-", event_id)

    if modified:
        print("\nÉVÉNEMENTS MODIFIÉS :")
        for item in modified:
            print(
                f"- {item['eventId']} "
                f"| Champs : {', '.join(item['fields'])}"
            )

    identical = not missing and not added and not modified

    if not identical:
        raise RuntimeError(
            "\nLes données candidates diffèrent de l'archive officielle. "
            "Le pipeline est interrompu. "
            "Aucune modification automatique n'a été effectuée."
        )

    print("\nVALIDATION : les deux archives sont strictement identiques.")
    print("L'archive officielle peut être utilisée sans modification.")

    return True


def main():
    if not STARTGG_TOKEN:
        raise RuntimeError(
            "STARTGG_TOKEN absent de la configuration."
        )

    print("=" * 60)
    print("COLLECTE DES INSCRIPTIONS DE SUNSET")
    print("=" * 60)

    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {STARTGG_TOKEN}",
        "Content-Type": "application/json",
    })

    try:
        first_user = request_page(session, 1)

        first_connection = first_user["events"]
        first_info = first_connection["pageInfo"]

        total_events = first_info["total"]
        total_pages = first_info["totalPages"]

        if total_pages < 1:
            raise RuntimeError("Pagination invalide.")

        print("Événements annoncés :", total_events)
        print("Pages annoncées :", total_pages)

        all_events = {}
        expected_total = total_events

        for page in range(1, total_pages + 1):
            user = (
                first_user
                if page == 1
                else request_page(session, page)
            )

            connection = user["events"]
            info = connection["pageInfo"]
            nodes = connection["nodes"]

            if info["page"] != page:
                raise RuntimeError(
                    f"Page incorrecte : attendue {page}, "
                    f"reçue {info['page']}."
                )

            if info["total"] != expected_total:
                raise RuntimeError(
                    "Le total annoncé a changé pendant la collecte."
                )

            print(
                f"Page {page}/{total_pages} "
                f"| Événements reçus : {len(nodes)}"
            )

            for event in nodes:
                event_id = str(event["id"])

                if event_id in all_events:
                    raise RuntimeError(
                        f"Événement dupliqué : {event_id}"
                    )

                all_events[event_id] = event

            if page < total_pages:
                time.sleep(0.5)

    finally:
        session.close()

    if len(all_events) != expected_total:
        raise RuntimeError(
            f"Collecte incomplète : "
            f"{len(all_events)}/{expected_total}."
        )

    results = []
    missing_entrants = []

    for event_id, event in all_events.items():
        game = event.get("videogame") or {}

        if str(game.get("id")) != str(VIDEOGAME_ID):
            raise RuntimeError(
                f"Jeu inattendu pour l'événement {event_id}."
            )

        tournament = event.get("tournament") or {}

        timestamp = (
            tournament.get("startAt")
            or event.get("startAt")
        )

        if get_year(timestamp) != RANKING_YEAR:
            continue

        entrant = event.get("userEntrant")

        if not entrant:
            missing_entrants.append({
                "eventId": event_id,
                "tournament": tournament.get("name"),
                "event": event.get("name"),
            })
            continue

        standing = entrant.get("standing") or {}

        results.append({
            "eventId": event_id,
            "tournament": tournament.get("name"),
            "event": event.get("name"),
            "entrantId": entrant.get("id"),
            "entrantName": entrant.get("name"),
            "seed": entrant.get("initialSeedNum"),
            "placement": standing.get("placement"),
            "numEntrants": event.get("numEntrants"),
            "isOnline": (
                event.get("isOnline")
                if event.get("isOnline") is not None
                else tournament.get("isOnline")
            ),
            "videogame": game.get("name"),
        })

    if missing_entrants:
        print("\nINSCRIPTIONS MANQUANTES :")

        for item in missing_entrants:
            print(
                f"- {item['tournament']} / {item['event']}"
            )

        raise RuntimeError(
            "Collecte interrompue : certaines inscriptions "
            "sont introuvables. Aucun candidat généré."
        )

    if not results:
        raise RuntimeError(
            "Aucun événement trouvé pour l'année cible."
        )

    results.sort(
        key=lambda item: item["eventId"],
        reverse=True,
    )

    # Le candidat est sauvegardé avant comparaison.
    # Il reste disponible même si la validation échoue.
    save_json(CANDIDATE_FILE, results)

    print("\n" + "=" * 60)
    print("COLLECTE TERMINÉE")
    print("=" * 60)
    print("Événements examinés :", len(all_events))
    print(f"Événements de {RANKING_YEAR} :", len(results))
    print("Inscriptions manquantes :", len(missing_entrants))
    print("Fichier candidat :", CANDIDATE_FILE)

    reference = load_existing_reference()
    compare_reference(results, reference)

    print("\nCollecteur validé : le pipeline peut continuer.")


if __name__ == "__main__":
    main()
