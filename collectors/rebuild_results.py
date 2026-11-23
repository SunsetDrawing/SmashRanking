import json
from pathlib import Path

from config.settings import RESULTS_FILE, RANKING_YEAR
from config.players import Player, get_player
from config.paths import get_player_paths


def load_json(path):
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

    temporary_path.replace(path)


def rebuild_results(player, year=None, reference_file=None):
    """
    Vérifie les sets collectés et, si une archive complète de référence
    est fournie, reconstruit une copie de cette archive dans le dossier
    individuel du joueur.

    Cette opération est une validation historique : elle ne constitue
    pas une méthode de collecte universelle pour les nouveaux joueurs.
    """

    if not isinstance(player, Player):
        raise TypeError("Un objet Player est attendu.")

    if year is None:
        year = RANKING_YEAR

    if reference_file is None:
        raise ValueError(
            "Une archive complète de référence est nécessaire pour "
            "reconstruire les enregistrements originaux. "
            "Fournissez reference_file explicitement."
        )

    paths = get_player_paths(player.tag, year)
    paths.create_directories()

    sets_file = paths.event_sets
    reference_file = Path(reference_file)

    print("=" * 55)
    print("RECONSTRUCTION ET VALIDATION DES RÉSULTATS")
    print("=" * 55)
    print(f"Joueur : {player.tag}")
    print(f"Année : {year}")
    print(f"Archive de référence : {reference_file}")
    print(f"Archive des sets : {sets_file}")

    original = load_json(reference_file)
    event_data = load_json(sets_file)

    if not isinstance(original, dict):
        raise RuntimeError("L'archive de référence doit être un objet JSON.")

    original_matches = original.get("matches")

    if not isinstance(original_matches, list):
        raise RuntimeError(
            "L'archive de référence ne contient pas de liste 'matches'."
        )

    if not isinstance(event_data, list) or not event_data:
        raise RuntimeError(
            "L'archive des sets est vide ou ne contient pas une liste."
        )

    # Indexation des matchs de référence.
    original_by_id = {}

    for match in original_matches:
        if not isinstance(match, dict) or "id" not in match:
            raise RuntimeError(
                "Enregistrement de match invalide dans l'archive de référence."
            )

        match_id = str(match["id"])

        if match_id in original_by_id:
            raise RuntimeError(
                f"Doublon dans l'archive de référence : {match_id}"
            )

        original_by_id[match_id] = match

    # Vérification des événements et des sets collectés.
    rebuilt_matches = []
    seen_ids = set()
    seen_event_ids = set()

    for event in event_data:
        if not isinstance(event, dict):
            raise RuntimeError("Enregistrement d'événement invalide.")

        if "eventId" not in event:
            raise RuntimeError("Un événement ne possède pas d'eventId.")

        event_id = str(event["eventId"])
        seen_event_ids.add(event_id)

        sets = event.get("sets", [])

        if not isinstance(sets, list):
            raise RuntimeError(
                f"La liste des sets est invalide pour {event.get('event')}."
            )

        expected = event.get("totalSets")

        if expected is not None and len(sets) != int(expected):
            raise RuntimeError(
                f"Collecte incomplète pour {event.get('event')} : "
                f"{len(sets)}/{expected} sets."
            )

        for current_set in sets:
            if not isinstance(current_set, dict) or "id" not in current_set:
                raise RuntimeError(
                    f"Set invalide dans l'événement {event.get('event')}."
                )

            set_id = str(current_set["id"])

            if set_id in seen_ids:
                raise RuntimeError(f"Set présent plusieurs fois : {set_id}")

            seen_ids.add(set_id)

            if set_id not in original_by_id:
                raise RuntimeError(
                    f"Set absent de l'archive de référence : {set_id}"
                )

            original_match = original_by_id[set_id]
            original_event = original_match.get("event") or {}

            if str(original_event.get("id")) != event_id:
                raise RuntimeError(
                    f"Incohérence d'événement pour le set {set_id}."
                )

            # Conserver l'enregistrement complet de l'archive de référence.
            rebuilt_matches.append(original_match)

    # Vérification que les deux archives contiennent exactement les mêmes IDs.
    original_ids = set(original_by_id)

    if seen_ids != original_ids:
        missing = sorted(original_ids - seen_ids)
        unexpected = sorted(seen_ids - original_ids)

        raise RuntimeError(
            "Archives différentes. "
            f"Sets absents : {len(missing)} ; "
            f"sets inattendus : {len(unexpected)}."
        )

    if len(rebuilt_matches) != len(original_matches):
        raise RuntimeError(
            "Le nombre de matchs reconstruits ne correspond pas "
            "au nombre de matchs de référence."
        )

    # Reconstruction dans un nouvel objet : la référence reste intacte.
    rebuilt = dict(original)
    rebuilt["matches"] = rebuilt_matches
    rebuilt["reconstruction"] = {
        "source": sets_file.name,
        "reference": reference_file.name,
        "player": player.tag,
        "year": year,
        "eventsVerified": len(seen_event_ids),
        "setsVerified": len(rebuilt_matches),
        "uniqueSets": len(seen_ids),
        "originalArchivePreserved": True,
    }

    output_file = paths.results.with_name(
        f"results_{year}.rebuilt.json"
    )

    save_json(output_file, rebuilt)

    print("\nRECONSTRUCTION VALIDÉE")
    print(f"Événements vérifiés : {len(seen_event_ids)}")
    print(f"Sets reconstruits : {len(rebuilt_matches)}")
    print("Identifiants identiques : OUI")
    print("Enregistrements complets conservés : OUI")
    print("Archive de référence préservée : OUI")
    print(f"\nFichier généré : {output_file}")

    return output_file


def main():
    """
    Compatibilité avec la validation historique de SUNSET.

    L'archive historique globale sert uniquement de référence.
    Les sets et le résultat reconstruit restent dans le dossier individuel.
    """

    player = get_player("SUNSET")

    return rebuild_results(
        player=player,
        year=RANKING_YEAR,
        reference_file=RESULTS_FILE,
    )


if __name__ == "__main__":
    main()
