
import json
import math

from config.settings import (
    RANKING_JSON_FILE,
    RANKING_CSV_FILE,
)

# ============================================================
# CONFIGURATION
# ============================================================

EXPECTED = {
    "events_total": 25,
    "events_ranked": 19,
    "events_excluded": 6,
    "placement_points": 274.0,
    "uf_points": 120.0,
    "total_points": 394.0,
}

TOLERANCE = 0.001

errors = []
warnings = []


# ============================================================
# FONCTIONS DE VALIDATION
# ============================================================

def check(condition, message):
    if condition:
        print(f"[OK] {message}")
    else:
        print(f"[ERREUR] {message}")
        errors.append(message)


def close(a, b):
    if a is None or b is None:
        return a is None and b is None

    return math.isclose(
        float(a),
        float(b),
        abs_tol=TOLERANCE,
    )


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Fichier introuvable : {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


# ============================================================
# CHARGEMENT
# ============================================================

def main():

    print("\n========== VALIDATION DU CLASSEMENT ==========\n")

    results = load_json(RANKING_JSON_FILE)

    check(
        RANKING_CSV_FILE.exists(),
        "Fichier CSV généré"
    )

    ranked_in_file = [
        r for r in results
        if not r["excluded"]
        and r["total_score"] is not None
    ]

    ranked = sorted(
        ranked_in_file,
        key=lambda r: r["ranking_position"] or 999,
    )

    excluded = [
        r for r in results
        if r["excluded"]
    ]

    placement_total = sum(
        r["placement_score"] or 0
        for r in ranked
    )

    uf_total = sum(
        r["uf_points"]
        for r in ranked
    )

    score_total = sum(
        r["total_score"]
        for r in ranked
    )

    # ========================================================
    # 1. NOMBRE D'ÉVÉNEMENTS
    # ========================================================

    print("\n--- Nombre d'événements ---")

    check(
        len(results) == EXPECTED["events_total"],
        f"Nombre total d'événements : {len(results)}",
    )

    check(
        len(ranked) == EXPECTED["events_ranked"],
        f"Événements retenus : {len(ranked)}",
    )

    check(
        len(excluded) == EXPECTED["events_excluded"],
        f"Événements exclus : {len(excluded)}",
    )

    # ========================================================
    # 2. TOTAUX
    # ========================================================

    print("\n--- Totaux ---")

    check(
        close(placement_total, EXPECTED["placement_points"]),
        f"Points de placement : {placement_total:.2f}",
    )

    check(
        close(uf_total, EXPECTED["uf_points"]),
        f"Points UF : {uf_total:.2f}",
    )

    check(
        close(score_total, EXPECTED["total_points"]),
        f"Score final : {score_total:.2f}",
    )

    # ========================================================
    # 3. COHÉRENCE INDIVIDUELLE
    # ========================================================

    print("\n--- Cohérence individuelle ---")

    for r in results:

        name = f"{r['tournament']} — {r['event']}"

        if r["excluded"]:

            check(
                close(r["placement_score"], 0)
                and close(r["uf_points"], 0)
                and close(r["total_score"], 0),
                f"Événement exclu sans points : {name}",
            )

            check(
                r["ranking_position"] is None,
                f"Événement exclu sans position : {name}",
            )

            continue

        # Calcul théorique des points de placement.
        expected_placement = (
            r["base_placement_points"]
            * r["rank_multiplier"]
            * r["category_multiplier"]
        )

        # Calcul théorique des points UF.
        expected_uf = sum(
            r["qualifying_uf_values"]
        ) * 10

        expected_total = (
            expected_placement + expected_uf
        )

        check(
            close(r["placement_score"], expected_placement),
            f"Calcul placement : {name}",
        )

        check(
            close(r["uf_points"], expected_uf),
            f"Calcul UF : {name}",
        )

        check(
            close(r["total_score"], expected_total),
            f"Score individuel : {name}",
        )

        check(
            all(
                uf >= 2
                for uf in r["qualifying_uf_values"]
            ),
            f"Seuil UF respecté : {name}",
        )

        check(
            r["base_placement_points"] is not None,
            f"Placement exploitable : {name}",
        )

    # ========================================================
    # 4. ORDRE DU CLASSEMENT
    # ========================================================

    print("\n--- Ordre du classement ---")

    scores_in_file = [
        r["total_score"]
        for r in ranked_in_file
    ]

    check(
        scores_in_file == sorted(
            scores_in_file,
            reverse=True,
        ),
        "Classement trié par score décroissant dans le fichier",
    )

    positions = [
        r["ranking_position"]
        for r in ranked
    ]

    check(
        positions == list(range(1, len(ranked) + 1)),
        "Positions du classement continues",
    )

    # ========================================================
    # 5. CLASSIFICATIONS
    # ========================================================

    print("\n--- Classification ---")

    for r in results:

        name = f"{r['tournament']} — {r['event']}"

        if r["classification"] in (
            "EXCLUDED_SWISS",
            "EXCLUDED_LADDER",
        ):

            check(
                r["excluded"],
                f"Exclusion correctement appliquée : {name}",
            )

        if r["classification"] == "AMATEUR":

            check(
                close(r["category_multiplier"], 0.50)
                or (
                    r["is_online"]
                    and close(r["category_multiplier"], 0.75)
                ),
                f"Multiplicateur Amateur cohérent : {name}",
            )

        if r["rank"] == "C":

            check(
                close(r["rank_multiplier"], 1.50),
                f"Multiplicateur de rang C : {name}",
            )

        elif r["rank"] == "D":

            check(
                close(r["rank_multiplier"], 1.25),
                f"Multiplicateur de rang D : {name}",
            )

        else:

            check(
                close(r["rank_multiplier"], 1.00),
                f"Multiplicateur sans rang : {name}",
            )

    # ========================================================
    # 6. ANOMALIES EXISTANTES
    # ========================================================

    for r in results:

        for anomaly in r.get("anomalies", []):

            warnings.append(
                f"{r['tournament']} — "
                f"{r['event']} : {anomaly}"
            )

    # ========================================================
    # BILAN FINAL
    # ========================================================

    print("\n================ BILAN =================")

    print(f"Événements : {len(results)}")
    print(f"Retenus : {len(ranked)}")
    print(f"Exclus : {len(excluded)}")

    print(f"Placement : {placement_total:.2f}")
    print(f"UF : {uf_total:.2f}")
    print(f"TOTAL : {score_total:.2f}")

    print("\n============= ANOMALIES =================")

    if warnings:

        for warning in warnings:
            print(f"[ATTENTION] {warning}")

    else:
        print("Aucune anomalie signalée.")

    # ========================================================
    # RÉSULTAT
    # ========================================================

    print("\n============== RÉSULTAT =================")

    if errors:

        print(
            f"ÉCHEC : {len(errors)} vérification(s) incorrecte(s)."
        )

        raise SystemExit(1)

    print(
        "SUCCÈS : toutes les vérifications sont passées."
    )


if __name__ == "__main__":
    main()
