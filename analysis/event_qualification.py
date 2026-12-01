"""Prepare a conservative review queue for Singles ranking eligibility.

This module does not approve events for ranking and never changes scores.
A name-based "singles" label is only a candidate requiring human verification.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from analysis.event_audit import classify_event, tournament_flags

SPECIAL_REVIEW_LABELS = {
    "squad_strike", "redemption", "amateur", "ladder", "waiting_list",
}


def qualify_event_for_review(
    event_name: str | None,
    tournament_name: str | None,
    start_at: int | None,
    end_at: int | None,
    entrant_size_min: int | None = None,
) -> dict[str, str]:
    """Return a review disposition, never a final ranking-eligibility decision."""
    format_label = classify_event(event_name)
    flags = tournament_flags(tournament_name, start_at, end_at)
    critical_flags = {"cancellation_name", "missing_date", "end_before_start"}
    if critical_flags.intersection(flags):
        disposition = "review_tournament"
        reason = "Cancellation or unreliable tournament dates require review"
    elif entrant_size_min is not None and entrant_size_min > 1:
        disposition = "exclude_non_singles_candidate"
        reason = f"Start.gg reports at least {entrant_size_min} participants per entrant"
    elif format_label == "doubles":
        if entrant_size_min == 1:
            disposition = "review_format_conflict"
            reason = "Event name indicates Doubles, but Start.gg reports one participant per entrant"
        else:
            disposition = "exclude_non_singles_candidate"
            reason = "Event name explicitly indicates Doubles"
    elif format_label in SPECIAL_REVIEW_LABELS:
        disposition = "review_special_bracket"
        reason = (
            f"Event name indicates {format_label.replace('_', ' ')}; "
            "individual entrant size does not establish Singles ranking eligibility"
        )
    elif entrant_size_min == 1:
        disposition = "review_singles_candidate"
        reason = (
            "Start.gg reports one participant per entrant; verify that the event "
            "is a standard Singles competition"
        )
    elif format_label == "singles":
        disposition = "review_singles_candidate"
        reason = "Singles-like name; verify actual format and event integrity"
    else:
        disposition = "review_unknown_format"
        reason = "Event name and available metadata do not establish a reliable format"

    if "duration_over_14_days" in flags:
        reason += "; tournament spans over 14 days and may be a series/container"
    return {
        "format_label": format_label,
        "review_disposition": disposition,
        "review_reason": reason,
        "tournament_flags": ";".join(flags),
        "entrant_size_evidence": (
            "startgg" if entrant_size_min is not None
            else "event_name_heuristic"
        ),
        "ranking_approved": "no",
    }


def build_qualification_review(db_path: str | Path) -> dict[str, Any]:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    try:
        rows = db.execute("""
            SELECT e.event_id, e.name AS event_name, e.tournament_id,
                   t.name AS tournament_name, t.start_at, t.end_at,
                   e.num_entrants, e.entrant_size_min,
                   COUNT(a.participant_id) AS appearances
            FROM events e
            JOIN tournaments t USING(tournament_id)
            LEFT JOIN player_appearances a USING(event_id)
            GROUP BY e.event_id
            ORDER BY t.name, e.name
        """).fetchall()
    finally:
        db.close()

    events = []
    counts: Counter[str] = Counter()
    for row in rows:
        decision = qualify_event_for_review(
            row["event_name"], row["tournament_name"],
            row["start_at"], row["end_at"], row["entrant_size_min"],
        )
        counts[decision["review_disposition"]] += 1
        events.append({
            "event_id": row["event_id"],
            "event_name": row["event_name"],
            "tournament_id": row["tournament_id"],
            "tournament_name": row["tournament_name"],
            "appearances": row["appearances"],
            "num_entrants": row["num_entrants"],
            "entrant_size_min": row["entrant_size_min"],
            **decision,
        })

    return {
        "policy": (
            "Review queue only. No event is approved for ranking automatically; "
            "name-based format labels are heuristic and all candidates require review."
        ),
        "event_count": len(events),
        "review_disposition_counts": dict(sorted(counts.items())),
        "ranking_approved_count": 0,
        "events": events,
    }


def write_outputs(report: dict[str, Any], output_dir: str | Path) -> None:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "event-qualification-review.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    fields = [
        "event_id", "event_name", "tournament_id", "tournament_name",
        "appearances", "num_entrants", "entrant_size_min",
        "format_label", "review_disposition", "entrant_size_evidence",
        "review_reason", "tournament_flags", "ranking_approved",
    ]
    with (output / "event-qualification-review.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(report["events"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/index/smashranking_players.sqlite3")
    parser.add_argument("--output-dir", default="exports/event-qualification-review")
    args = parser.parse_args(argv)
    report = build_qualification_review(args.db)
    write_outputs(report, args.output_dir)
    print(f"Events queued for review: {report['event_count']}")
    for disposition, count in report["review_disposition_counts"].items():
        print(f"{disposition}: {count}")
    print("Events approved for ranking: 0 (manual validation required)")
    print(f"Reports written to: {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
