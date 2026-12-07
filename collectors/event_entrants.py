
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from config.settings import (
    STARTGG_TOKEN,
    STARTGG_API_URL,
    RANKING_YEAR,
    EVENT_ENTRANTS_FILE,
)
from config.players import Player, get_player
from config.identity import resolve_player_identity
from config.paths import get_player_paths


# Identifiant start.gg de Super Smash Bros. Ultimate.
VIDEOGAME_ID = 1386

PER_PAGE = 50
MAX_RETRIES = 3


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
    path = Path(path)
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


def request_page(session, page, user_id, per_page=PER_PAGE):
    payload = {
        "query": QUERY,
        "variables": {
            "userId": str(user_id),
            "page": page,
            "perPage": per_page,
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


def load_existing_reference(reference_file):
    reference_file = Path(reference_file)

    if not reference_file.exists():
        raise RuntimeError(
            "Archive officielle introuvable : "
            f"{reference_file}\n"
            "La comparaison est interrompue par sécurité."
        )

    with reference_file.open("r", encoding="utf-8") as file:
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
            "Le traitement est interrompu. "
            "Aucune modification automatique n'a été effectuée."
        )

    print("\nVALIDATION : les deux archives sont strictement identiques.")
    print("L'archive officielle reste inchangée.")

    return True


def promote_candidate_to_archive(candidate_file, archive_file):
    """Promote un candidat vers l'archive individuelle sans écrasement."""
    candidate_file = Path(candidate_file)
    archive_file = Path(archive_file)

    if not candidate_file.exists():
        raise RuntimeError(f"Fichier candidat introuvable : {candidate_file}")

    with candidate_file.open("r", encoding="utf-8") as file:
        candidate = json.load(file)

    if not isinstance(candidate, list) or not candidate:
        raise RuntimeError("Le candidat est vide ou invalide.")

    index_by_event_id(candidate, "le fichier candidat")

    # Une archive existante n'est jamais remplacée par des données différentes.
    if archive_file.exists():
        with archive_file.open("r", encoding="utf-8") as file:
            existing_archive = json.load(file)

        if not isinstance(existing_archive, list) or not existing_archive:
            raise RuntimeError(
                "L'archive individuelle existante est invalide. "
                "Aucun remplacement effectué."
            )

        if existing_archive != candidate:
            raise RuntimeError(
                "L'archive individuelle existe déjà et diffère du candidat. "
                "Aucun remplacement effectué."
            )

        print("\nL'archive individuelle existe déjà et est identique.")
        print("Aucune réécriture nécessaire.")
        return archive_file

    save_json(archive_file, candidate)
    print("\nPROMOTION VALIDÉE")
    print("Archive individuelle créée :", archive_file)
    return archive_file


def promote_player_candidate(player, year=None, confirm=False):
    """Promote manuellement un candidat après validation explicite."""
    if not isinstance(player, Player):
        raise TypeError("Un objet Player est attendu.")

    if not confirm:
        raise RuntimeError(
            "Promotion non effectuée. Utilisez confirm=True après vérification."
        )

    if year is None:
        year = RANKING_YEAR

    paths = get_player_paths(player.tag, year)
    paths.create_directories()

    return promote_candidate_to_archive(
        paths.event_entrants_candidate,
        paths.event_entrants,
    )


def collect_paginated_events(
    session,
    user_id,
    first_user,
    total_events,
    total_pages,
    request_page_fn=request_page,
    per_page=PER_PAGE,
    max_attempts=MAX_RETRIES,
    retry_delay=2,
    sleep_fn=time.sleep,
    fallback_page_sizes=(25, 10),
):
    """Collect every event, retrying pages and then restarting with smaller pages.

    A smaller page size is a recovery strategy for unstable Start.gg offset
    pagination. Every strategy starts from page one and must independently
    produce exactly total_events unique IDs before its result is accepted.
    """
    page_sizes = []
    for size in (per_page, *fallback_page_sizes):
        size = int(size)
        if size > 0 and size not in page_sizes:
            page_sizes.append(size)

    if not page_sizes:
        raise ValueError("Au moins une taille de page positive est requise.")

    expected_initial_pages = (total_events + per_page - 1) // per_page
    if int(total_pages) != expected_initial_pages:
        raise RuntimeError(
            "Pagination initiale incohérente : "
            f"{total_pages} pages annoncées pour {total_events} événements "
            f"avec {per_page} résultats par page "
            f"(attendu : {expected_initial_pages})."
        )

    strategy_errors = []

    for page_size in page_sizes:
        pages = (total_events + page_size - 1) // page_size
        all_events = {}
        duplicate_ids = []
        failed_page = None
        failure_detail = None

        print(
            f"\nNouvelle stratégie de pagination : "
            f"{page_size} événements par page ({pages} pages)."
        )

        for page in range(1, pages + 1):
            expected_count = min(
                page_size,
                total_events - ((page - 1) * page_size),
            )
            page_nodes = None
            last_page_info = {}
            nodes = []

            for attempt in range(1, max_attempts + 1):
                if page == 1 and attempt == 1 and page_size == per_page:
                    user = first_user
                else:
                    user = request_page_fn(
                        session, page, user_id, page_size
                    )

                connection = user.get("events") or {}
                info = connection.get("pageInfo") or {}
                nodes = connection.get("nodes") or []
                last_page_info = info

                if int(info.get("page", -1)) != page:
                    raise RuntimeError(
                        f"Page incorrecte : attendue {page}, "
                        f"reçue {info.get('page')}."
                    )
                if int(info.get("total", -1)) != total_events:
                    raise RuntimeError(
                        "Le total annoncé par start.gg a changé pendant "
                        f"la collecte (page {page} : {info.get('total')} "
                        f"au lieu de {total_events})."
                    )
                if info.get("perPage") is not None and int(
                    info["perPage"]
                ) != page_size:
                    raise RuntimeError(
                        f"Taille de page incorrecte : demandée {page_size}, "
                        f"reçue {info.get('perPage')}."
                    )

                if len(nodes) == expected_count:
                    page_nodes = nodes
                    break
                if len(nodes) > expected_count:
                    raise RuntimeError(
                        f"Page {page} surchargée : {len(nodes)} événements "
                        f"reçus, {expected_count} attendus."
                    )

                print(
                    f"Page {page}/{pages} sous-remplie : "
                    f"{len(nodes)}/{expected_count} événements "
                    f"(tentative {attempt}/{max_attempts})."
                )
                if attempt < max_attempts:
                    sleep_fn(retry_delay * attempt)

            if page_nodes is None:
                returned_ids = [
                    str(item.get("id"))
                    for item in nodes
                    if isinstance(item, dict) and item.get("id") is not None
                ]
                failed_page = page
                failure_detail = (
                    f"Page {page} toujours incomplète après "
                    f"{max_attempts} tentatives : {len(nodes)}/"
                    f"{expected_count} événements. "
                    f"IDs reçus : {', '.join(returned_ids)}. "
                    f"PageInfo : {last_page_info}."
                )
                break

            print(
                f"Page {page}/{pages} | Événements reçus : "
                f"{len(page_nodes)} | Total annoncé : {total_events}"
            )

            for event in page_nodes:
                event_id = str(event["id"])
                if event_id in all_events:
                    duplicate_ids.append(event_id)
                else:
                    all_events[event_id] = event

            if page < pages:
                sleep_fn(0.5)

        if failed_page is None and duplicate_ids:
            failure_detail = (
                "Doublons détectés entre les pages : "
                + ", ".join(sorted(set(duplicate_ids)))
            )
        elif failed_page is None and len(all_events) != total_events:
            failure_detail = (
                f"Collecte incomplète : {len(all_events)}/"
                f"{total_events} événements uniques."
            )

        if failure_detail is None:
            print(
                f"Pagination validée avec {page_size} résultats par page : "
                f"{len(all_events)}/{total_events} événements uniques."
            )
            return all_events

        strategy_errors.append(
            f"{page_size}/page : {failure_detail}"
        )
        print(
            f"Échec avec {page_size} résultats par page. "
            "La collecte complète sera recommencée avec une page plus petite."
        )

    raise RuntimeError(
        "Toutes les stratégies de pagination Start.gg ont échoué. "
        "Aucune archive ne sera promue. Détails : "
        + " | ".join(strategy_errors)
    )


def collect_event_entrants(player, year=None, reference_file=None):
    """
    Collecte les événements d'un joueur pour une année donnée.

    reference_file est facultatif :
    lorsqu'il est fourni, le candidat est comparé strictement
    à cette archive. L'archive de référence n'est jamais modifiée.
    """

    if not isinstance(player, Player):
        raise TypeError("Un objet Player est attendu.")

    if not STARTGG_TOKEN:
        raise RuntimeError(
            "STARTGG_TOKEN absent de la configuration."
        )

    if year is None:
        year = RANKING_YEAR

    # Résolution et validation de l'identité.
    identity = resolve_player_identity(player)
    user_id = identity["startgg_user_id"]

    # Construction des chemins propres au joueur.
    paths = get_player_paths(player.tag, year)
    paths.create_directories()

    candidate_file = paths.event_entrants_candidate

    print("=" * 60)
    print(f"COLLECTE DES INSCRIPTIONS DE {player.tag}")
    print("=" * 60)
    print("Start.gg User ID :", user_id)
    print("Année :", year)
    print("Fichier candidat :", candidate_file)

    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {STARTGG_TOKEN}",
        "Content-Type": "application/json",
    })

    try:
        first_user = request_page(session, 1, user_id)

        first_connection = first_user["events"]
        first_info = first_connection["pageInfo"]

        total_events = first_info["total"]
        total_pages = first_info["totalPages"]

        if total_pages < 1:
            raise RuntimeError("Pagination invalide.")

        print("Événements annoncés :", total_events)
        print("Pages annoncées :", total_pages)

        expected_total = int(total_events)
        total_pages = int(total_pages)

        all_events = collect_paginated_events(
            session=session,
            user_id=user_id,
            first_user=first_user,
            total_events=expected_total,
            total_pages=total_pages,
        )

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

        if get_year(timestamp) != year:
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

    # Le candidat est sauvegardé avant toute comparaison.
    save_json(candidate_file, results)

    print("\n" + "=" * 60)
    print("COLLECTE TERMINÉE")
    print("=" * 60)
    print("Joueur :", player.tag)
    print("Événements examinés :", len(all_events))
    print(f"Événements de {year} :", len(results))
    print("Inscriptions manquantes :", len(missing_entrants))
    print("Fichier candidat :", candidate_file)

    if reference_file is not None:
        reference = load_existing_reference(reference_file)

        # La promotion est autorisée uniquement après comparaison stricte.
        compare_reference(results, reference)

        promote_candidate_to_archive(
            candidate_file,
            paths.event_entrants,
        )
    else:
        print(
            "\nAucune archive de référence fournie. "
            "Le candidat est conservé pour vérification."
        )
        print("Aucune archive individuelle n'a été créée.")

    return results


def main():
    """Collect event registrations for a configured player profile.

    Without CLI arguments, preserve the historical SUNSET/reference workflow.
    For a new profile, use --player TAG and --promote to explicitly promote
    the validated candidate into that player's isolated archive.
    """
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", help="Configured player tag.")
    parser.add_argument("--year", type=int, default=RANKING_YEAR)
    parser.add_argument("--startgg-user-id", type=int, help="Verified public Start.gg user ID.")
    parser.add_argument("--startgg-player-id", type=int, help="Verified public Start.gg player ID.")
    parser.add_argument("--promote", action="store_true", help="Promote the validated candidate.")
    args = parser.parse_args()

    if args.startgg_user_id or args.startgg_player_id:
        if not args.player or not args.startgg_user_id or not args.startgg_player_id:
            parser.error("External identities require --player, --startgg-user-id and --startgg-player-id.")
        player = Player(
            tag=args.player,
            startgg_user_id=args.startgg_user_id,
            startgg_player_id=args.startgg_player_id,
        )
    elif args.player:
        player = get_player(args.player)
    else:
        if args.promote:
            parser.error("--promote requires --player.")
        player = get_player("SUNSET")
        return collect_event_entrants(player=player, year=args.year, reference_file=EVENT_ENTRANTS_FILE)

    results = collect_event_entrants(
        player=player,
        year=args.year,
        reference_file=None,
    )

    if args.promote:
        promote_player_candidate(
            player=player,
            year=args.year,
            confirm=True,
        )

    return results


if __name__ == "__main__":
    main()
