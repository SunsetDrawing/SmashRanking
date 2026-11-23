
import json

from config.settings import (
    RESULTS_FILE,
    EVENT_SETS_FILE,
)


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

    temporary_path.replace(path)


def main():
    print("=" * 55)
    print("RECONSTRUCTION DE L'ARCHIVE DES SETS")
    print("=" * 55)

    # Chargement des deux archives existantes.
    original = load_json(RESULTS_FILE)
    event_data = load_json(EVENT_SETS_FILE)

    original_matches = original.get("matches", [])

    if not isinstance(event_data, list):
        raise RuntimeError("event_sets_2026.json doit contenir une liste.")

    # Indexation des anciens matchs par identifiant.
    original_by_id = {}

    for match in original_matches:
        match_id = str(match["id"])

        if match_id in original_by_id:
            raise RuntimeError(f"Doublon dans results_2026.json : {match_id}")

        original_by_id[match_id] = match

    # Parcours des événements et vérification de leurs sets.
    rebuilt_matches = []
    seen_ids = set()
    event_count = 0

    for event in event_data:
        event_count += 1

        event_id = str(event["eventId"])
        sets = event.get("sets", [])

        expected = event.get("totalSets")

        if expected is not None and len(sets) != expected:
            raise RuntimeError(
                f"Collecte incomplète pour {event.get('event')} : "
                f"{len(sets)}/{expected} sets."
            )

        for current_set in sets:
            set_id = str(current_set["id"])

            if set_id in seen_ids:
                raise RuntimeError(f"Set présent plusieurs fois : {set_id}")

            seen_ids.add(set_id)

            if set_id not in original_by_id:
                raise RuntimeError(
                    f"Set absent de l'archive originale : {set_id}"
                )

            original_match = original_by_id[set_id]

            original_event = original_match.get("event") or {}

            if str(original_event.get("id")) != event_id:
                raise RuntimeError(
                    f"Incohérence d'événement pour le set {set_id}."
                )

            # On conserve l'enregistrement complet d'origine.
            rebuilt_matches.append(original_match)

    # Vérification de l'égalité des identifiants.
    original_ids = set(original_by_id)

    if seen_ids != original_ids:
        missing = original_ids - seen_ids
        unexpected = seen_ids - original_ids

        raise RuntimeError(
            f"Archives différentes. "
            f"Absents : {len(missing)} ; inattendus : {len(unexpected)}."
        )

    if len(rebuilt_matches) != 97:
        raise RuntimeError(
            f"Nombre inattendu de sets : {len(rebuilt_matches)} au lieu de 97."
        )

    # Reconstruction sans modifier l'archive originale.
    rebuilt = dict(original)
    rebuilt["matches"] = rebuilt_matches

    rebuilt["reconstruction"] = {
        "source": EVENT_SETS_FILE.name,
        "eventsVerified": event_count,
        "setsVerified": len(rebuilt_matches),
        "uniqueSets": len(seen_ids),
        "originalArchivePreserved": True,
    }

    output_file = RESULTS_FILE.with_name(
        "results_2026.rebuilt.json"
    )

    save_json(output_file, rebuilt)

    print("\nRECONSTRUCTION VALIDÉE")
    print(f"Événements vérifiés : {event_count}")
    print(f"Sets reconstruits : {len(rebuilt_matches)}")
    print("Identifiants identiques : OUI")
    print("Enregistrements complets conservés : OUI")
    print(f"\nFichier généré : {output_file}")


if __name__ == "__main__":
    main()
