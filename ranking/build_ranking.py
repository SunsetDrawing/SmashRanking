
import json
import csv

from ranking.rank_profiles import load_rank_profiles, resolve_rank_multiplier

from config.settings import (
    EVENT_ENTRANTS_FILE,
    SUPERMAJOR_FILE,
    RANKING_JSON_FILE,
    RANKING_CSV_FILE,
)

# ============================================================
# CONFIGURATION
# ============================================================

CATEGORY_MULTIPLIERS = {
    "STANDARD": 1.00,
    "AMATEUR": 0.50,
    "ONLINE": 0.75,
}

SWISS_KEYWORDS = ("swiss",)
LADDER_KEYWORDS = ("ladder",)
AMATEUR_KEYWORDS = ("via redemptionis",)
DOUBLES_KEYWORDS = ("double", "2v2", "randub")


# ============================================================
# CHARGEMENT DES DONNÉES
# ============================================================

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Fichier introuvable : {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


# ============================================================
# CLASSIFICATION
# ============================================================

def classify_event(event_name, is_online, teams_format=None):
    name = event_name.lower()
    normalized_format = str(teams_format or "").strip().upper()

    if normalized_format == "DOUBLES" or any(
        word in name for word in DOUBLES_KEYWORDS
    ):
        return "EXCLUDED_DOUBLES"

    if any(word in name for word in LADDER_KEYWORDS):
        return "EXCLUDED_LADDER"

    if any(word in name for word in SWISS_KEYWORDS):
        return "EXCLUDED_SWISS"

    if any(word in name for word in AMATEUR_KEYWORDS):
        return "AMATEUR"

    if is_online:
        return "ONLINE"

    return "STANDARD"


# ============================================================
# UPSET FACTORS
# ============================================================

def get_qualifying_ufs(matches):
    qualifying = []

    for match in matches:
        # Supermajor can include future bracket slots. Only completed matches
        # may contribute upset points. Legacy records without a status remain
        # supported for backwards compatibility.
        match_status = match.get("match_status")
        if match_status is not None and str(match_status).upper() != "COMPLETE":
            continue

        uf = match.get("upset_factor")

        if uf is None:
            continue

        if uf >= 2:
            qualifying.append(uf)

    return qualifying


# ============================================================
# EXPORTS
# ============================================================

def export_results(results, json_path=None, csv_path=None):
    json_path = json_path or RANKING_JSON_FILE
    csv_path = csv_path or RANKING_CSV_FILE
    json_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    with json_path.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            results,
            file,
            ensure_ascii=False,
            indent=2,
        )

    if not results:
        print("Aucun résultat à exporter.")
        return

    fieldnames = list(results[0].keys())

    with csv_path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()

        for result in results:
            row = result.copy()

            row["qualifying_uf_values"] = json.dumps(
                row["qualifying_uf_values"]
            )

            row["anomalies"] = json.dumps(
                row["anomalies"],
                ensure_ascii=False,
            )

            writer.writerow(row)


# ============================================================
# CALCUL DU CLASSEMENT
# ============================================================

def build_ranking(
    startgg_file=None,
    supermajor_file=None,
    ranking_json_file=None,
    ranking_csv_file=None,
    export=True,
    rank_profile_name=None,
    rank_profile_file=None,
):
    """Build one player's ranking from explicitly supplied input files.

    Defaults preserve the historical global pipeline. Supplying individual
    paths allows multiple player profiles to use the same scoring engine
    without mixing their event records or exports.
    """
    startgg_file = startgg_file or EVENT_ENTRANTS_FILE
    supermajor_file = supermajor_file or SUPERMAJOR_FILE
    ranking_json_file = ranking_json_file or RANKING_JSON_FILE
    ranking_csv_file = ranking_csv_file or RANKING_CSV_FILE

    rank_config = load_rank_profiles(rank_profile_file)
    selected_profile_name = rank_profile_name or rank_config["default_profile"]
    if selected_profile_name not in rank_config["profiles"]:
        raise ValueError(f"Unknown rank profile: {selected_profile_name}")
    rank_profile = rank_config["profiles"][selected_profile_name]

    startgg_events = load_json(startgg_file)
    supermajor_events = load_json(supermajor_file)

    if not isinstance(startgg_events, list):
        raise ValueError("Start.gg events must be a JSON list.")
    if not isinstance(supermajor_events, list):
        raise ValueError("Supermajor events must be a JSON list.")

    startgg_ids = [str(item.get("eventId", "")) for item in startgg_events]
    supermajor_ids = [
        str(item.get("startgg_event_id", "")) for item in supermajor_events
    ]
    if any(not event_id for event_id in startgg_ids):
        raise ValueError("A Start.gg event is missing eventId.")
    if any(not event_id for event_id in supermajor_ids):
        raise ValueError("A Supermajor event is missing startgg_event_id.")
    if len(startgg_ids) != len(set(startgg_ids)):
        raise ValueError("Duplicate Start.gg event IDs in ranking input.")
    if len(supermajor_ids) != len(set(supermajor_ids)):
        raise ValueError("Duplicate Supermajor event IDs in ranking input.")

    supermajor_by_id = {
        str(item["startgg_event_id"]): item
        for item in supermajor_events
    }

    results = []

    for sg in startgg_events:

        event_id = str(sg["eventId"])
        event_name = sg["event"]
        tournament = sg["tournament"]

        sm = supermajor_by_id.get(event_id)

        # Les deux sources sont conservées ; le calcul retient le minimum
        # lorsqu’elles sont disponibles toutes les deux.
        participants_startgg = sg.get("numEntrants")
        placement = sg.get("placement")
        online_sg = bool(sg.get("isOnline", False))

        # ----------------------------------------------------
        # DONNÉES SUPERMAJOR
        # ----------------------------------------------------

        if sm is not None:

            event_data = sm.get("event", {})
            matches = sm.get("matches", [])
            event_status = event_data.get("event_status")
            event_complete = event_data.get("is_complete")
            event_is_final = (
                event_complete is True
                or (
                    event_complete is None
                    and (
                        event_status is None
                        or str(event_status).upper() == "COMPLETE"
                    )
                )
            )

            online_sm = bool(event_data.get("online", False))
            online_mismatch = online_sg != online_sm

            # Rang de l'événement, jamais celui du joueur.
            tier_data = event_data.get("defacto_tier") or {}
            rank = tier_data.get("tier")

            supermajor_participants = event_data.get(
                "num_entrants"
            )

            supermajor_placement = (
                sm.get("player", {}).get("placement")
            )

            qualifying_ufs = get_qualifying_ufs(matches)

        else:

            event_data = {}
            matches = []
            event_status = None
            event_complete = None
            event_is_final = True

            online_sm = None
            online_mismatch = False

            rank = None

            supermajor_participants = None
            supermajor_placement = None

            qualifying_ufs = []

        # A live/preview Supermajor event is not a final result yet.
        # Keep it in the audit output, but do not score or rank it.
        event_pending = not event_is_final

        # Start.gg remains authoritative when it provides a placement.
        # Supermajor is a field-level fallback only for known, matched events.
        if placement is not None:
            placement_used = placement
            placement_source = "startgg_only"
        elif supermajor_placement is not None:
            placement_used = supermajor_placement
            placement_source = "supermajor_only"
        else:
            placement_used = None
            placement_source = "missing"

        # ----------------------------------------------------
        # NOMBRE DE PARTICIPANTS RETENU POUR LE CALCUL
        # ----------------------------------------------------

        if participants_startgg is not None and supermajor_participants is not None:
            participants = min(participants_startgg, supermajor_participants)
            participants_source = "minimum_both"
        elif participants_startgg is not None:
            participants = participants_startgg
            participants_source = "startgg_only"
        elif supermajor_participants is not None:
            participants = supermajor_participants
            participants_source = "supermajor_only"
        else:
            participants = None
            participants_source = "missing"

        participants_delta = (
            participants_startgg - supermajor_participants
            if participants_startgg is not None and supermajor_participants is not None
            else None
        )

        # ----------------------------------------------------
        # CLASSIFICATION
        # ----------------------------------------------------

        is_online = online_sg or bool(online_sm)

        classification = classify_event(
            event_name,
            is_online,
            event_data.get("teams_format"),
        )

        excluded = classification.startswith("EXCLUDED")

        rank_multiplier, rank_status = resolve_rank_multiplier(
            rank, rank_profile
        )

        category_multiplier = CATEGORY_MULTIPLIERS.get(
            classification,
            1.0,
        )

        # Les multiplicateurs de catégorie ne se cumulent pas.
        # Amateur + Online : on conserve le multiplicateur
        # le plus élevé, soit 0.75.
        if classification == "AMATEUR" and is_online:
            category_multiplier = max(0.50, 0.75)

        # ----------------------------------------------------
        # POINTS DE PLACEMENT
        # ----------------------------------------------------

        if participants is not None and placement_used is not None:
            base_placement = participants - placement_used
        else:
            base_placement = None

        # ----------------------------------------------------
        # POINTS UF
        # ----------------------------------------------------

        # Les points UF ne sont jamais multipliés.
        uf_points = sum(qualifying_ufs) * 10

        # ----------------------------------------------------
        # SCORE FINAL
        # ----------------------------------------------------

        if excluded:

            placement_score = 0
            uf_points = 0
            total_score = 0

        elif event_pending:

            placement_score = None
            uf_points = 0
            total_score = None

        elif base_placement is not None:

            placement_score = (
                base_placement
                * rank_multiplier
                * category_multiplier
            )

            total_score = placement_score + uf_points

        else:

            placement_score = None
            total_score = None

        # ----------------------------------------------------
        # ANOMALIES
        # ----------------------------------------------------

        anomalies = []

        if rank_status == "UNCONFIGURED":
            anomalies.append("RANK_MULTIPLIER_UNCONFIGURED")
        elif rank_status == "UNKNOWN":
            anomalies.append("UNKNOWN_TOURNAMENT_RANK")

        if sm is None:
            anomalies.append("SUPERMAJOR_ABSENT")

        if event_pending:
            anomalies.append("EVENT_NOT_COMPLETE")

        if (
            participants is not None
            and placement_used is not None
            and placement_used > participants
        ):
            anomalies.append(
                "PLACEMENT_SUPERIEUR_AUX_PARTICIPANTS"
            )

        if online_mismatch:
            anomalies.append("ONLINE_INCOHERENT")

        if (
            participants_startgg is not None
            and supermajor_participants is not None
            and participants_startgg != supermajor_participants
        ):
            anomalies.append("NOMBRE_PARTICIPANTS_DIFFERENT")

        if (
            supermajor_placement is not None
            and placement != supermajor_placement
        ):
            anomalies.append("PLACEMENT_DIFFERENT")

        # ----------------------------------------------------
        # ENREGISTREMENT
        # ----------------------------------------------------

        result = {
            "event_id": event_id,
            "tournament": tournament,
            "event": event_name,
            "classification": classification,
            "excluded": excluded,

            "participants_startgg": participants_startgg,
            "participants_supermajor": supermajor_participants,
            "participants_used": participants,
            "participants_source": participants_source,
            "participants_delta": participants_delta,

            "placement_startgg": placement,
            "placement_supermajor": supermajor_placement,
            "placement_used": placement_used,
            "placement_source": placement_source,

            "base_placement_points": base_placement,

            "rank": rank,
            "rank_multiplier": rank_multiplier,
            "rank_status": rank_status,
            "rank_profile": selected_profile_name,
            "category_multiplier": category_multiplier,

            "is_online": is_online,
            "online_mismatch": online_mismatch,

            "qualifying_uf_values": qualifying_ufs,
            "uf_points": uf_points,

            "placement_score": placement_score,
            "total_score": total_score,

            "match_count": len(matches),
            "completed_match_count": sum(
                1 for match in matches
                if str(match.get("match_status", "")).upper() == "COMPLETE"
            ),
            "event_status": event_status,
            "event_complete": event_complete,
            "anomalies": anomalies,

            "ranking_position": None,
        }

        results.append(result)

    # ========================================================
    # CONSTRUCTION DU CLASSEMENT
    # ========================================================

    ranked = [
        result
        for result in results
        if (
            not result["excluded"]
            and result["total_score"] is not None
        )
    ]

    # Tri décroissant, avec stabilité en cas d'égalité.
    ranked.sort(
        key=lambda result: result["total_score"],
        reverse=True,
    )

    for index, result in enumerate(ranked, start=1):
        result["ranking_position"] = index

    ranked_ids = {
        result["event_id"]
        for result in ranked
    }

    unranked = [
        result
        for result in results
        if result["event_id"] not in ranked_ids
    ]

    final_results = ranked + unranked

    # ========================================================
    # EXPORTS
    # ========================================================

    if export:
        export_results(
            final_results,
            json_path=ranking_json_file,
            csv_path=ranking_csv_file,
        )

    # ========================================================
    # BILAN FINAL
    # ========================================================

    total_placement = sum(
        result["placement_score"] or 0
        for result in ranked
    )

    total_uf = sum(
        result["uf_points"]
        for result in ranked
    )

    total_points = sum(
        result["total_score"]
        for result in ranked
    )

    print("\n========== CLASSEMENT 2026 ==========\n")

    for result in ranked:

        print(
            f"{result['ranking_position']:>2}. "
            f"{result['tournament']} — {result['event']}\n"

            f"    Placement : "
            f"{result['placement_used']} / "
            f"{result['participants_used']} "
            f"(Start.gg: {result['participants_startgg']}, "
            f"Supermajor: {result['participants_supermajor']})\n"

            f"    Rang : "
            f"{result['rank'] or 'Non classé'} "
            f"(x{result['rank_multiplier']})\n"

            f"    Catégorie : "
            f"{result['classification']} "
            f"(x{result['category_multiplier']})\n"

            f"    Placement : "
            f"{result['placement_score']}\n"

            f"    UF : "
            f"{result['qualifying_uf_values']} "
            f"= {result['uf_points']} points\n"

            f"    TOTAL : "
            f"{result['total_score']}\n"
        )

    # ========================================================
    # RÉCAPITULATIF
    # ========================================================

    unconfigured_rank_count = sum(
        1 for result in results
        if result["rank_status"] in {"UNCONFIGURED", "UNKNOWN"}
    )

    excluded_count = sum(
        1
        for result in results
        if result["excluded"]
    )

    print("================ BILAN =================")

    print(f"Événements récupérés : {len(results)}")
    print(f"Événements classés : {len(ranked)}")
    print(f"Événements exclus : {excluded_count}")
    print(f"Rangs sans multiplicateur configuré ou inconnus : {unconfigured_rank_count}")

    print(f"Points de placement : {total_placement:.2f}")
    print(f"Points UF : {total_uf}")
    print(f"TOTAL : {total_points:.2f}")

    # ========================================================
    # ANOMALIES
    # ========================================================

    print("\n========== ANOMALIES À EXAMINER ==========")

    for result in final_results:

        if result["anomalies"]:

            print(
                f"{result['tournament']} — "
                f"{result['event']} : "
                f"{', '.join(result['anomalies'])}"
            )

    # ========================================================
    # FIN
    # ========================================================

    if export:
        print("\nFichiers générés :")
        print(ranking_csv_file)
        print(ranking_json_file)

    print("\nTraitement terminé.")
    return final_results


if __name__ == "__main__":
    build_ranking()
