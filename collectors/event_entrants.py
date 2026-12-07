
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

    if paths.archive_manifest_candidate.exists():
        with paths.archive_manifest_candidate.open("r", encoding="utf-8") as file:
            manifest = json.load(file)
        if manifest.get("status") == "partial":
            print(
                "Promotion complète ignorée : le candidat est partiel. "
                "Il sera publié séparément avec son avertissement."
            )
            return paths.event_entrants_candidate

    if paths.event_entrants.exists() and paths.archive_manifest.exists():
        with paths.archive_manifest.open("r", encoding="utf-8") as file:
            existing_manifest = json.load(file)
        with paths.archive_manifest_candidate.open("r", encoding="utf-8") as file:
            candidate_manifest = json.load(file)
        if existing_manifest.get("status") == "partial" and candidate_manifest.get("status") == "complete":
            candidate = json.loads(paths.event_entrants_candidate.read_text(encoding="utf-8"))
            save_json(paths.event_entrants, candidate)
            save_json(paths.archive_manifest, candidate_manifest)
            print("Archive partielle remplacée par une collecte complète.")
            return paths.event_entrants

    promoted = promote_candidate_to_archive(
        paths.event_entrants_candidate,
        paths.event_entrants,
    )
    if paths.archive_manifest_candidate.exists():
        manifest = json.loads(paths.archive_manifest_candidate.read_text(encoding="utf-8"))
        save_json(paths.archive_manifest, manifest)
    return promoted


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
    allow_partial=False,
    return_metadata=False,
):
    """Collect all pages, optionally retaining the best validated partial result."""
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
            f"avec {per_page} résultats par page (attendu : {expected_initial_pages})."
        )

    strategy_errors = []
    best_events = {}
    best_page_size = None
    short_page_ranges = []

    for page_size in page_sizes:
        pages = (total_events + page_size - 1) // page_size
        all_events = {}
        duplicate_ids = []
        failure_detail = None

        print(
            f"\nNouvelle stratégie de pagination : "
            f"{page_size} événements par page ({pages} pages)."
        )

        page_errors = []
        page_warnings = []
        for page in range(1, pages + 1):
            expected_count = min(page_size, total_events - ((page - 1) * page_size))
            page_nodes = None
            last_page_info = {}
            nodes = []

            for attempt in range(1, max_attempts + 1):
                user = (
                    first_user
                    if page == 1 and attempt == 1 and page_size == per_page
                    else request_page_fn(session, page, user_id, page_size)
                )
                connection = user.get("events") or {}
                info = connection.get("pageInfo") or {}
                nodes = connection.get("nodes") or []
                last_page_info = info

                if int(info.get("page", -1)) != page:
                    raise RuntimeError(
                        f"Page incorrecte : attendue {page}, reçue {info.get('page')}."
                    )
                if int(info.get("total", -1)) != total_events:
                    raise RuntimeError(
                        "Le total annoncé par start.gg a changé pendant "
                        f"la collecte (page {page} : {info.get('total')} au lieu de {total_events})."
                    )
                if info.get("perPage") is not None and int(info["perPage"]) != page_size:
                    raise RuntimeError(
                        f"Taille de page incorrecte : demandée {page_size}, reçue {info.get('perPage')}."
                    )
                if len(nodes) > page_size:
                    raise RuntimeError(
                        f"Page {page} hors limite : {len(nodes)} événements reçus "
                        f"pour une taille demandée de {page_size}."
                    )

                # Start.gg can return short pages before the advertised final page.
                # Retry them, but keep the usable records and continue: a later page
                # may contain the shifted records. Completeness is decided globally
                # from unique event IDs, not from each page's expected length.
                if len(nodes) >= expected_count:
                    page_nodes = nodes
                    break
                print(
                    f"Page {page}/{pages} sous-remplie : {len(nodes)}/{expected_count} "
                    f"(tentative {attempt}/{max_attempts})."
                )
                if attempt < max_attempts:
                    sleep_fn(retry_delay * attempt)

            if page_nodes is None:
                page_nodes = nodes
                short_page_ranges.append((page, page_size))
                returned_ids = [
                    str(item.get("id")) for item in nodes
                    if isinstance(item, dict) and item.get("id") is not None
                ]
                page_warnings.append(
                    f"Page {page} toujours incomplète après {max_attempts} tentatives : "
                    f"{len(nodes)}/{expected_count} événements. "
                    f"IDs reçus : {', '.join(returned_ids)}. PageInfo : {last_page_info}."
                )

            print(
                f"Page {page}/{pages} | Événements reçus : {len(page_nodes)} "
                f"| Total annoncé : {total_events}"
            )
            for event in page_nodes:
                if not isinstance(event, dict) or event.get("id") is None:
                    page_errors.append(f"Événement sans identifiant sur la page {page}.")
                    continue
                event_id = str(event["id"])
                if event_id in all_events:
                    duplicate_ids.append(event_id)
                else:
                    all_events[event_id] = event
            if page < pages:
                sleep_fn(0.5)

        if duplicate_ids:
            page_errors.append(
                "Doublons détectés entre les pages : "
                + ", ".join(sorted(set(duplicate_ids)))
            )
        if len(all_events) != total_events:
            page_errors.append(
                f"Collecte incomplète : {len(all_events)}/{total_events} événements uniques."
            )
        failure_detail = None if not page_errors else " ".join(page_errors + page_warnings)

        if failure_detail is None:
            metadata = {
                "complete": True,
                "expected_event_count": total_events,
                "retrieved_event_count": len(all_events),
                "missing_event_count": 0,
                "page_size": page_size,
                "pagination_errors": [],
            }
            print(
                f"Pagination validée avec {page_size} résultats par page : "
                f"{len(all_events)}/{total_events} événements uniques."
            )
            return (all_events, metadata) if return_metadata else all_events

        strategy_errors.append(f"{page_size}/page : {failure_detail}")
        if len(all_events) > len(best_events):
            best_events = dict(all_events)
            best_page_size = page_size
        print(
            f"Échec avec {page_size} résultats par page. "
            "La collecte complète sera recommencée avec une page plus petite."
        )

    if allow_partial and best_events:
        # A short offset page can hide a single record even when later pages
        # are readable. Probe the affected absolute positions individually
        # (perPage=1) to recover a missing node without trusting page counts.
        # Prefer the narrowest short range so we make the fewest API calls.
        if short_page_ranges:
            narrowest_size = min(size for _page, size in short_page_ranges)
            probe_ranges = sorted(
                (page, size)
                for page, size in set(short_page_ranges)
                if size == narrowest_size
            )
            for short_page, size in probe_ranges:
                first_offset = (short_page - 1) * size
                last_offset = min(first_offset + size, total_events)
                print(
                    "Diagnostic ciblé des positions "
                    f"{first_offset + 1} à {last_offset} avec perPage=1."
                )
                for offset in range(first_offset, last_offset):
                    probe_page = offset + 1
                    try:
                        user = request_page_fn(session, probe_page, user_id, 1)
                        connection = user.get("events") or {}
                        info = connection.get("pageInfo") or {}
                        nodes = connection.get("nodes") or []
                        if int(info.get("page", -1)) != probe_page:
                            raise RuntimeError(
                                f"Page de diagnostic incorrecte : attendue {probe_page}, "
                                f"reçue {info.get('page')}."
                            )
                        if int(info.get("total", -1)) != total_events:
                            raise RuntimeError(
                                "Le total annoncé a changé pendant le diagnostic "
                                f"(page {probe_page} : {info.get('total')})."
                            )
                        if info.get("perPage") is not None and int(info["perPage"]) != 1:
                            raise RuntimeError(
                                f"Taille de page de diagnostic incorrecte : {info.get('perPage')}."
                            )
                        if len(nodes) > 1:
                            raise RuntimeError(
                                f"Diagnostic page {probe_page} : {len(nodes)} nœuds pour perPage=1."
                            )
                        if nodes:
                            event = nodes[0]
                            if not isinstance(event, dict) or event.get("id") is None:
                                raise RuntimeError(
                                    f"Diagnostic page {probe_page} : événement sans identifiant."
                                )
                            event_id = str(event["id"])
                            if event_id not in best_events:
                                best_events[event_id] = event
                                print(
                                    f"Événement récupéré à la position {probe_page} : {event_id}."
                                )
                    except Exception as exc:
                        print(
                            f"Diagnostic position {probe_page} impossible : {exc}"
                        )
                    sleep_fn(1)

        recovered = len(best_events) == total_events
        metadata = {
            "complete": recovered,
            "expected_event_count": total_events,
            "retrieved_event_count": len(best_events),
            "missing_event_count": max(0, total_events - len(best_events)),
            "page_size": 1 if recovered else best_page_size,
            "pagination_errors": [] if recovered else strategy_errors,
            "pagination_warnings": strategy_errors if recovered else [],
        }
        if recovered:
            print(
                "Pagination validée après récupération ciblée : "
                f"{len(best_events)}/{total_events} événements uniques."
            )
        else:
            print(
                "Archive partielle conservée : "
                f"{len(best_events)}/{total_events} événements uniques."
            )
        return (best_events, metadata) if return_metadata else best_events

    raise RuntimeError(
        "Toutes les stratégies de pagination Start.gg ont échoué. "
        "Aucune archive ne sera promue. Détails : " + " | ".join(strategy_errors)
    )

def collect_event_entrants(player, year=None, reference_file=None, allow_partial=False):
    """Collect a player's event registrations and write an auditable manifest."""
    if not isinstance(player, Player):
        raise TypeError("Un objet Player est attendu.")
    if not STARTGG_TOKEN:
        raise RuntimeError("STARTGG_TOKEN absent de la configuration.")
    if year is None:
        year = RANKING_YEAR

    identity = resolve_player_identity(player)
    user_id = identity["startgg_user_id"]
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
        first_info = (first_user.get("events") or {}).get("pageInfo") or {}
        expected_total = int(first_info.get("total", 0))
        total_pages = int(first_info.get("totalPages", 0))
        if total_pages < 1:
            raise RuntimeError("Pagination invalide.")
        print("Événements annoncés :", expected_total)
        print("Pages annoncées :", total_pages)

        if allow_partial:
            all_events, pagination = collect_paginated_events(
                session=session, user_id=user_id, first_user=first_user,
                total_events=expected_total, total_pages=total_pages,
                allow_partial=True, return_metadata=True,
            )
        else:
            all_events = collect_paginated_events(
                session=session, user_id=user_id, first_user=first_user,
                total_events=expected_total, total_pages=total_pages,
            )
            pagination = {
                "complete": True,
                "expected_event_count": expected_total,
                "retrieved_event_count": len(all_events),
                "missing_event_count": 0,
                "page_size": PER_PAGE,
                "pagination_errors": [],
            }
    finally:
        session.close()

    results = []
    missing_entrants = []
    for event_id, event in all_events.items():
        game = event.get("videogame") or {}
        if str(game.get("id")) != str(VIDEOGAME_ID):
            raise RuntimeError(f"Jeu inattendu pour l'événement {event_id}.")
        tournament = event.get("tournament") or {}
        timestamp = tournament.get("startAt") or event.get("startAt")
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

    if missing_entrants and not allow_partial:
        raise RuntimeError(
            "Collecte interrompue : certaines inscriptions sont introuvables. "
            "Aucun candidat généré."
        )
    if not results:
        raise RuntimeError("Aucun événement exploitable trouvé pour l'année cible.")

    results.sort(key=lambda item: item["eventId"], reverse=True)
    complete = pagination["complete"] and not missing_entrants
    if not complete and not allow_partial:
        raise RuntimeError("Collecte incomplète. Aucun candidat généré.")

    manifest = {
        "schema_version": 1,
        "tag": player.tag,
        "year": year,
        "source": "start.gg",
        "inventory_scope": "all_startgg_user_events",
        "status": "complete" if complete else "partial",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "expected_event_count": pagination["expected_event_count"],
        "retrieved_event_count": pagination["retrieved_event_count"],
        "missing_event_count": pagination["missing_event_count"],
        "events_for_year_retrieved": len(results),
        "missing_entrant_count": len(missing_entrants),
        "missing_entrants": missing_entrants,
        "page_size": pagination["page_size"],
        "pagination_errors": pagination["pagination_errors"],
        "pagination_warnings": pagination.get("pagination_warnings", []),
    }

    save_json(candidate_file, results)
    save_json(paths.archive_manifest_candidate, manifest)
    print(
        f"Archive {manifest['status']} : "
        f"{manifest['retrieved_event_count']}/{manifest['expected_event_count']} "
        "événements récupérés."
    )

    if reference_file is not None:
        if not complete:
            raise RuntimeError("Une archive partielle ne peut pas être comparée ni promue.")
        reference = load_existing_reference(reference_file)
        compare_reference(results, reference)
        promote_candidate_to_archive(candidate_file, paths.event_entrants)
        save_json(paths.archive_manifest, manifest)
    else:
        print("Candidat conservé pour validation/promotion ultérieure.")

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
    parser.add_argument("--allow-partial", action="store_true", help="Keep a clearly marked partial candidate if all pagination strategies fail.")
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
        allow_partial=args.allow_partial,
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
