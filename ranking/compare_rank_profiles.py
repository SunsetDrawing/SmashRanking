"""Compare two tournament-rank profiles on the same player's archived data.

This is a read-only simulation: it never changes the active profile or the
player's normal ranking exports.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from config.paths import get_player_paths
from config.settings import RANKING_YEAR
from ranking.build_ranking import build_ranking

DEFAULT_PROFILE_FILE = Path(__file__).resolve().parents[1] / "config" / "rank_profiles.experimental.json"


def _score_total(results: list[dict[str, Any]]) -> float:
    return round(sum(
        float(row["total_score"])
        for row in results
        if not row["excluded"] and row["total_score"] is not None
    ), 2)


def compare_rank_profiles(
    player_tag: str,
    year: int | None = None,
    baseline_profile: str = "legacy",
    candidate_profile: str = "progressive_v1",
    profile_file: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run both profiles against identical archives and export a comparison."""
    year = RANKING_YEAR if year is None else year
    paths = get_player_paths(player_tag, year)
    profiles_path = Path(profile_file) if profile_file else DEFAULT_PROFILE_FILE

    def calculate(profile_name: str) -> list[dict[str, Any]]:
        # build_ranking's normal export paths are deliberately disabled.
        with redirect_stdout(io.StringIO()):
            return build_ranking(
                startgg_file=paths.event_entrants,
                supermajor_file=paths.supermajor,
                export=False,
                rank_profile_name=profile_name,
                rank_profile_file=profiles_path,
            )

    baseline = calculate(baseline_profile)
    candidate = calculate(candidate_profile)

    baseline_by_id = {str(row["event_id"]): row for row in baseline}
    candidate_by_id = {str(row["event_id"]): row for row in candidate}
    if baseline_by_id.keys() != candidate_by_id.keys():
        raise ValueError("The two profiles did not produce the same event set.")

    events = []
    for event_id, old in baseline_by_id.items():
        new = candidate_by_id[event_id]
        old_score = old["total_score"]
        new_score = new["total_score"]
        delta = (
            round(float(new_score) - float(old_score), 2)
            if old_score is not None and new_score is not None
            else None
        )
        events.append({
            "event_id": event_id,
            "tournament": old["tournament"],
            "event": old["event"],
            "rank": new["rank"],
            "classification": old["classification"],
            "excluded": old["excluded"],
            "placement_startgg": old["placement_startgg"],
            "participants_startgg": old["participants_startgg"],
            "participants_supermajor": old["participants_supermajor"],
            "participants_used": old["participants_used"],
            "participants_source": old["participants_source"],
            "participants_delta": old["participants_delta"],
            "baseline_rank_multiplier": old["rank_multiplier"],
            "candidate_rank_multiplier": new["rank_multiplier"],
            "baseline_rank_status": old["rank_status"],
            "candidate_rank_status": new["rank_status"],
            "baseline_placement_score": old["placement_score"],
            "candidate_placement_score": new["placement_score"],
            "uf_points": old["uf_points"],
            "baseline_total_score": old_score,
            "candidate_total_score": new_score,
            "score_delta": delta,
            "baseline_position": old["ranking_position"],
            "candidate_position": new["ranking_position"],
            "position_gain": (
                old["ranking_position"] - new["ranking_position"]
                if old["ranking_position"] is not None
                and new["ranking_position"] is not None
                else None
            ),
            "anomalies": old["anomalies"],
        })

    events.sort(
        key=lambda row: (
            row["score_delta"] is None,
            -(row["score_delta"] or 0),
            row["event_id"],
        )
    )
    baseline_total = _score_total(baseline)
    candidate_total = _score_total(candidate)
    comparable = [row for row in events if row["score_delta"] is not None]
    changed = [row for row in comparable if row["score_delta"] != 0]
    discrepancies = [
        row for row in events
        if any(item in row["anomalies"] for item in (
            "NOMBRE_PARTICIPANTS_DIFFERENT",
            "PLACEMENT_DIFFERENT",
            "ONLINE_INCOHERENT",
        ))
    ]

    report = {
        "schema_version": 1,
        "player": player_tag,
        "year": year,
        "input": {
            "startgg_archive": str(paths.event_entrants),
            "supermajor_archive": str(paths.supermajor),
            "profile_file": str(profiles_path),
        },
        "profiles": {
            "baseline": baseline_profile,
            "candidate": candidate_profile,
        },
        "summary": {
            "events_total": len(events),
            "events_scored": len(comparable),
            "events_changed": len(changed),
            "baseline_total": baseline_total,
            "candidate_total": candidate_total,
            "score_delta": round(candidate_total - baseline_total, 2),
            "events_with_source_discrepancies": len(discrepancies),
        },
        "source_discrepancies": discrepancies,
        "events": events,
    }

    destination = Path(output_dir) if output_dir else paths.exports
    destination.mkdir(parents=True, exist_ok=True)
    json_path = destination / f"rank_profile_comparison_{year}.json"
    csv_path = destination / f"rank_profile_comparison_{year}.csv"
    report["output"] = {"json": str(json_path), "csv": str(csv_path)}
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    fieldnames = list(events[0].keys()) if events else []
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if fieldnames:
            writer.writeheader()
            for row in events:
                csv_row = row.copy()
                csv_row["anomalies"] = json.dumps(
                    csv_row["anomalies"], ensure_ascii=False
                )
                writer.writerow(csv_row)

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", required=True, help="Configured player tag.")
    parser.add_argument("--year", type=int, default=RANKING_YEAR)
    parser.add_argument("--baseline", default="legacy")
    parser.add_argument("--candidate", default="progressive_v1")
    parser.add_argument("--profile-file", type=Path, default=DEFAULT_PROFILE_FILE)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    report = compare_rank_profiles(
        player_tag=args.player,
        year=args.year,
        baseline_profile=args.baseline,
        candidate_profile=args.candidate,
        profile_file=args.profile_file,
        output_dir=args.output_dir,
    )
    summary = report["summary"]
    print(f"Comparaison {report['player']} — {report['year']}")
    print(f"{args.baseline}: {summary['baseline_total']:.2f}")
    print(f"{args.candidate}: {summary['candidate_total']:.2f}")
    print(f"Écart: {summary['score_delta']:+.2f}")
    print(f"Événements modifiés: {summary['events_changed']}/{summary['events_scored']}")
    print(f"Écarts de sources: {summary['events_with_source_discrepancies']}")
    print(f"JSON: {report['output']['json']}")
    print(f"CSV: {report['output']['csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
