"""Build a collective Power Ranking from isolated player archives."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from config.paths import get_player_paths
from ranking.build_ranking import build_ranking

RANK_PROFILE_FILE = Path(__file__).resolve().parents[1] / "config" / "rank_profiles.experimental.json"


def build_power_ranking(
    player_tags: list[str],
    year: int,
    rank_profile_name: str = "legacy",
    *,
    profile_file: str | Path = RANK_PROFILE_FILE,
    allow_partial_archives: bool = False,
) -> dict[str, Any]:
    """Aggregate individual event scores without changing the scoring engine."""
    if len(player_tags) < 2:
        raise ValueError("A Power Ranking nécessite au moins deux joueurs.")
    if len({tag.casefold() for tag in player_tags}) != len(player_tags):
        raise ValueError("Le roster contient des tags en double.")

    players: list[dict[str, Any]] = []
    missing_archives: list[dict[str, str]] = []
    partial_archives: list[dict[str, Any]] = []

    for tag in player_tags:
        paths = get_player_paths(tag, year)
        missing = [
            str(path)
            for path in (paths.event_entrants, paths.supermajor)
            if not path.is_file()
        ]
        if missing:
            missing_archives.append({"tag": tag, "missing_files": missing})
            continue

        manifest = {}
        manifest_path = getattr(paths, "archive_manifest", None)
        if manifest_path is not None and manifest_path.is_file():
            import json
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        archive_status = manifest.get("status", "complete")
        if archive_status == "partial":
            partial_info = {
                "tag": tag,
                "expected_event_count": manifest.get("expected_event_count"),
                "retrieved_event_count": manifest.get("retrieved_event_count"),
                "missing_event_count": manifest.get("missing_event_count"),
                "missing_entrant_count": manifest.get("missing_entrant_count", 0),
            }
            partial_archives.append(partial_info)
            if not allow_partial_archives:
                raise ValueError({
                    "code": "PARTIAL_ARCHIVES_REQUIRES_CONSENT",
                    "players": partial_archives,
                })

        event_results = build_ranking(
            startgg_file=paths.event_entrants,
            supermajor_file=paths.supermajor,
            export=False,
            rank_profile_name=rank_profile_name,
            rank_profile_file=profile_file,
        )
        scored = [
            event for event in event_results
            if not event["excluded"] and event["total_score"] is not None
        ]
        excluded = [event for event in event_results if event["excluded"]]
        unscored = [
            event for event in event_results
            if not event["excluded"] and event["total_score"] is None
        ]
        placement_points = sum(event["placement_score"] or 0 for event in scored)
        uf_points = sum(event["uf_points"] for event in scored)
        players.append({
            "tag": tag,
            "archive_status": archive_status,
            "archive_expected_events": manifest.get("expected_event_count"),
            "archive_retrieved_events": manifest.get("retrieved_event_count"),
            "archive_missing_events": manifest.get("missing_event_count"),
            "total_score": round(placement_points + uf_points, 2),
            "placement_points": round(placement_points, 2),
            "uf_points": round(uf_points, 2),
            "events_total": len(event_results),
            "events_scored": len(scored),
            "events_excluded": len(excluded),
            "events_unscored": len(unscored),
            "anomaly_count": sum(bool(event["anomalies"]) for event in event_results),
            "anomalies": [
                {
                    "event_id": event["event_id"],
                    "tournament": event["tournament"],
                    "event": event["event"],
                    "anomalies": event["anomalies"],
                }
                for event in event_results if event["anomalies"]
            ],
            "events": event_results,
        })

    if missing_archives:
        raise FileNotFoundError(missing_archives)

    players.sort(key=lambda player: (-player["total_score"], player["tag"].casefold()))
    previous_score: float | None = None
    current_position = 0
    for index, player in enumerate(players, start=1):
        if previous_score is None or player["total_score"] != previous_score:
            current_position = index
        player["position"] = current_position
        previous_score = player["total_score"]

    return {
        "schema_version": 1,
        "ranking_type": "power_ranking",
        "year": year,
        "rank_profile": rank_profile_name,
        "players_count": len(players),
        "partial": bool(partial_archives),
        "archive_warnings": partial_archives,
        "players": players,
    }
