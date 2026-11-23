
import json
import time
from datetime import datetime, timezone

import requests

from config.settings import (
    STARTGG_TOKEN,
    STARTGG_API_URL,
    STARTGG_PLAYER_ID,
    PLAYER_TAG,
    RANKING_YEAR,
    RESULTS_FILE,
)

# ============================================================
# CONFIGURATION
# ============================================================

TOKEN = STARTGG_TOKEN
URL = STARTGG_API_URL

PLAYER_ID = STARTGG_PLAYER_ID
YEAR = RANKING_YEAR

PER_PAGE = 5
MAX_PAGE_ATTEMPTS = 3
PAGE_RETRY_DELAY = 3
PAGE_DELAY = 0.5

OUTPUT_FILE = RESULTS_FILE

if not TOKEN:
    raise SystemExit(
        "Token start.gg introuvable dans le fichier .env"
    )


# ============================================================
# REQUÊTE GRAPHQL
# ============================================================

QUERY = """
query GetPlayerSets($playerId: ID!, $page: Int!, $perPage: Int!) {
    player(id: $playerId) {
        id
        gamerTag
        prefix

        sets(
            page: $page
            perPage: $perPage
            filters: {
                playerIds: [$playerId]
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
                state
                completedAt
                fullRoundText
                displayScore
                winnerId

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

                event {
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
                }
            }
        }
    }
}
"""


# ============================================================
# SESSION API
# ============================================================

session = requests.Session()

session.headers.update({
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json",
})


# ============================================================
# REQUÊTES API
# ============================================================

def request_api(page):
    """
    Récupère une page de sets depuis start.gg.
    Réessaie en cas de limitation temporaire HTTP 429.
    """

    payload = {
        "query": QUERY,
        "variables": {
            "playerId": PLAYER_ID,
            "page": page,
            "perPage": PER_PAGE,
        },
    }

    for attempt in range(1, MAX_PAGE_ATTEMPTS + 1):

        try:
            response = session.post(
                URL,
                json=payload,
                timeout=45,
            )

            if response.status_code == 429:
                print(
                    f"Limite API atteinte "
                    f"(tentative {attempt}/{MAX_PAGE_ATTEMPTS})."
                )

                if attempt < MAX_PAGE_ATTEMPTS:
                    time.sleep(10)
                    continue

                raise RuntimeError(
                    f"Limite API persistante sur la page {page}."
                )

            response.raise_for_status()

            result = response.json()

            if result.get("errors"):
                raise RuntimeError(
                    json.dumps(
                        result["errors"],
                        indent=2,
                        ensure_ascii=False,
                    )
                )

            player = (
                (result.get("data") or {}).get("player")
            )

            if player is None:
                raise RuntimeError(
                    f"Joueur introuvable dans la réponse "
                    f"de la page {page}."
                )

            return player

        except requests.RequestException as error:

            if attempt == MAX_PAGE_ATTEMPTS:
                raise RuntimeError(
                    f"Échec de la requête API page {page} : {error}"
                ) from error

            print(
                f"Erreur réseau page {page} "
                f"(tentative {attempt}/{MAX_PAGE_ATTEMPTS})."
            )

            time.sleep(3)

    raise RuntimeError(
        f"Impossible de récupérer la page {page}."
    )


# ============================================================
# OUTILS
# ============================================================

def get_year(timestamp):
    """Convertit un timestamp Unix en année UTC."""

    if not timestamp:
        return None

    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    ).year


def get_page_data(player):
    """Extrait les sets et les informations de pagination."""

    connection = player.get("sets") or {}

    nodes = connection.get("nodes") or []
    page_info = connection.get("pageInfo") or {}

    return nodes, page_info


# ============================================================
# COLLECTE COMPLÈTE
# ============================================================

def collect_all_matches():

    print("=" * 45)
    print("       SMASH RANKING - COLLECTOR")
    print("=" * 45)

    print(f"\nJoueur : {PLAYER_TAG}")
    print(f"Player ID : {PLAYER_ID}")
    print(f"Année ciblée : {YEAR}\n")

    first_page = request_api(1)

    player = first_page

    first_nodes, page_info = get_page_data(first_page)

    total_sets = page_info.get("total")
    total_pages = page_info.get("totalPages")

    if total_sets is None or total_pages is None:
        raise RuntimeError(
            "Informations de pagination manquantes dans la réponse API."
        )

    total_sets = int(total_sets)
    total_pages = int(total_pages)

    print(f"Matchs disponibles : {total_sets}")
    print(f"Pages à télécharger : {total_pages}\n")

    all_matches = {}
    downloaded = 0

    for page in range(1, total_pages + 1):

        nodes = None
        info = None

        # ----------------------------------------------------
        # RÉCUPÉRATION AVEC NOUVELLES TENTATIVES
        # ----------------------------------------------------

        for attempt in range(1, MAX_PAGE_ATTEMPTS + 1):

            current_player = (
                first_page
                if page == 1
                else request_api(page)
            )

            nodes, info = get_page_data(current_player)

            # Une page vide est anormale si elle est
            # intermédiaire et que des résultats sont annoncés.
            if nodes or page == total_pages:
                break

            print(
                f"ATTENTION : page {page} vide "
                f"(tentative {attempt}/{MAX_PAGE_ATTEMPTS})."
            )

            if attempt < MAX_PAGE_ATTEMPTS:
                time.sleep(PAGE_RETRY_DELAY)

        # ----------------------------------------------------
        # CONTRÔLE DE LA PAGE
        # ----------------------------------------------------

        if not nodes:
            raise RuntimeError(
                f"La page {page} reste vide après "
                f"{MAX_PAGE_ATTEMPTS} tentatives."
            )

        print(
            f"Page {page}/{total_pages} "
            f"| Reçus : {len(nodes)} "
            f"| Page API : {info.get('page')} "
            f"| Total annoncé : {info.get('total')}"
        )

        for match in nodes:

            match_id = str(match["id"])
            all_matches[match_id] = match

        downloaded += len(nodes)

        if page < total_pages:
            time.sleep(PAGE_DELAY)

    # --------------------------------------------------------
    # VÉRIFICATION GLOBALE
    # --------------------------------------------------------

    unique_count = len(all_matches)

    print("\n========== VERIFICATION ==========")
    print(f"Total annoncé : {total_sets}")
    print(f"Total reçu : {downloaded}")
    print(f"Matchs uniques : {unique_count}")

    if downloaded != total_sets:
        raise RuntimeError(
            f"Nombre reçu incorrect : {downloaded}/{total_sets}."
        )

    if unique_count != total_sets:
        raise RuntimeError(
            f"Collecte incomplète : "
            f"{unique_count} matchs uniques sur {total_sets} annoncés."
        )

    print("Collecte complète selon le total annoncé.")

    return player, all_matches, total_sets, downloaded


# ============================================================
# FILTRAGE ANNÉE ET JEU
# ============================================================

def filter_matches(all_matches):

    eligible_matches = []

    ignored_year = 0
    ignored_game = 0
    missing_dates = 0

    for match in all_matches.values():

        event = match.get("event") or {}
        tournament = event.get("tournament") or {}
        videogame = event.get("videogame") or {}

        timestamp = (
            tournament.get("startAt")
            or event.get("startAt")
        )

        if not timestamp:
            missing_dates += 1
            continue

        if get_year(timestamp) != YEAR:
            ignored_year += 1
            continue

        game_name = videogame.get("name") or ""

        if game_name.lower() != "super smash bros. ultimate":
            ignored_game += 1
            continue

        eligible_matches.append(match)

    return (
        eligible_matches,
        ignored_year,
        ignored_game,
        missing_dates,
    )


# ============================================================
# EXPORT JSON
# ============================================================

def export_results(
    player,
    total_sets,
    downloaded,
    all_matches,
    eligible_matches,
    ignored_year,
    ignored_game,
    missing_dates,
):

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output = {
        "player": {
            "id": PLAYER_ID,
            "gamerTag": player["gamerTag"],
            "prefix": player["prefix"],
        },
        "year": YEAR,
        "collection": {
            "totalMatches": total_sets,
            "downloadedMatches": downloaded,
            "uniqueMatches": len(all_matches),
            "eligibleMatches": len(eligible_matches),
            "ignoredOtherYears": ignored_year,
            "ignoredOtherGames": ignored_game,
            "missingDates": missing_dates,
        },
        "matches": eligible_matches,
    }

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:

        json.dump(
            output,
            file,
            indent=4,
            ensure_ascii=False,
        )

    return output


# ============================================================
# BILAN
# ============================================================

def print_summary(
    total_sets,
    downloaded,
    all_matches,
    eligible_matches,
    missing_dates,
):

    tournaments = {}

    for match in eligible_matches:

        event = match.get("event") or {}
        tournament = event.get("tournament") or {}

        tournament_id = tournament.get("id")

        if tournament_id:
            tournaments[str(tournament_id)] = (
                tournament.get("name")
            )

    print("\n" + "=" * 45)
    print("             COLLECTE TERMINEE")
    print("=" * 45)

    print(f"Matchs annoncés : {total_sets}")
    print(f"Matchs téléchargés : {downloaded}")
    print(f"Matchs uniques : {len(all_matches)}")
    print(f"Matchs éligibles en {YEAR} : {len(eligible_matches)}")
    print(f"Tournois identifiés : {len(tournaments)}")
    print(f"Dates manquantes : {missing_dates}")

    print("\nFichier généré :")
    print(OUTPUT_FILE)

    print("\nTournois identifiés :")

    for name in tournaments.values():
        print("-", name)


# ============================================================
# EXÉCUTION
# ============================================================

def main():

    player, all_matches, total_sets, downloaded = (
        collect_all_matches()
    )

    (
        eligible_matches,
        ignored_year,
        ignored_game,
        missing_dates,
    ) = filter_matches(all_matches)

    export_results(
        player,
        total_sets,
        downloaded,
        all_matches,
        eligible_matches,
        ignored_year,
        ignored_game,
        missing_dates,
    )

    print_summary(
        total_sets,
        downloaded,
        all_matches,
        eligible_matches,
        missing_dates,
    )


if __name__ == "__main__":
    main()
