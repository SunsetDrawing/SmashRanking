
import sys
import time
import traceback

from config.settings import (
    check_environment,
    EVENT_ENTRANTS_FILE,
    EVENT_SETS_FILE,
    STANDINGS_FILE,
    SUPERMAJOR_FILE,
    RANKING_JSON_FILE,
    RANKING_CSV_FILE,
)

from collectors.event_entrants import main as collect_event_entrants
from collectors.event_sets import main as collect_event_sets
from collectors.standings import main as collect_standings
from collectors.supermajor import main as collect_supermajor

from ranking.build_ranking import build_ranking
from ranking.validate_ranking import main as validate_ranking


def run_step(name, function):
    print("\n" + "=" * 65)
    print(f"ÉTAPE : {name}")
    print("=" * 65)

    start = time.time()

    try:
        function()
    except Exception:
        print(f"\nÉCHEC : {name}")
        traceback.print_exc()
        raise RuntimeError(
            f"Le pipeline a été interrompu pendant : {name}"
        )

    elapsed = time.time() - start
    print(f"\nÉtape terminée en {elapsed:.1f} secondes.")


def verify_file(path, description):
    if not path.exists():
        raise FileNotFoundError(
            f"{description} introuvable : {path}"
        )

    if path.stat().st_size == 0:
        raise RuntimeError(
            f"{description} est vide : {path}"
        )

    print(f"[OK] {description} : {path.name}")


def verify_collections():
    print("\nVÉRIFICATION DES FICHIERS")

    verify_file(EVENT_ENTRANTS_FILE, "Inscriptions")
    verify_file(EVENT_SETS_FILE, "Sets par événement")
    verify_file(STANDINGS_FILE, "Standings")
    verify_file(SUPERMAJOR_FILE, "Données Supermajor")


def verify_exports():
    print("\nVÉRIFICATION DES EXPORTS")

    verify_file(RANKING_JSON_FILE, "Classement JSON")
    verify_file(RANKING_CSV_FILE, "Classement CSV")


def main():
    start = time.time()

    print("=" * 65)
    print("          SMASH RANKING - PIPELINE AUTOMATISÉ")
    print("=" * 65)

    print("\nVérification de la configuration...")
    check_environment()
    print("Configuration : OK")

    run_step(
        "1/6 - Découverte des événements et inscriptions",
        collect_event_entrants,
    )

    run_step(
        "2/6 - Collecte des sets",
        collect_event_sets,
    )

    run_step(
        "3/6 - Collecte des standings",
        collect_standings,
    )

    run_step(
        "4/6 - Collecte Supermajor",
        collect_supermajor,
    )

    verify_collections()

    run_step(
        "5/6 - Construction du classement",
        build_ranking,
    )

    run_step(
        "6/6 - Validation du classement",
        validate_ranking,
    )

    verify_exports()

    elapsed = time.time() - start

    print("\n" + "=" * 65)
    print("             PIPELINE TERMINÉ AVEC SUCCÈS")
    print("=" * 65)

    print(f"Durée totale : {elapsed:.1f} secondes")
    print(f"Classement JSON : {RANKING_JSON_FILE}")
    print(f"Classement CSV  : {RANKING_CSV_FILE}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("\nPIPELINE INTERROMPU :", error)
        sys.exit(1)
